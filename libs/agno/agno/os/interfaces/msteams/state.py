import asyncio
import inspect
import json
import time
from collections import OrderedDict
from time import time_ns
from typing import Any, AsyncGenerator, Dict, List, NamedTuple, Optional, Tuple, Type, cast
from uuid import uuid4

from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.os.interfaces.msteams.helpers import TeamsChannelAccount, _format_exception
from agno.session.agent import AgentSession
from agno.session.team import TeamSession
from agno.session.workflow import WorkflowSession
from agno.utils.log import log_debug, log_warning


class _ActivityDeduplicator:
    """Bounded, best-effort deduplication per process; another worker may run a retry again."""

    DEDUP_TTL_SECONDS = 600.0
    DEDUP_MAX_ENTRIES = 4096

    def __init__(self) -> None:
        self._seen: OrderedDict[Tuple[str, str], float] = OrderedDict()

    def is_duplicate(self, conversation_id: str, activity_id: str) -> bool:
        key = (conversation_id, activity_id)
        now = time.monotonic()
        expired = [aid for aid, ts in self._seen.items() if now - ts > self.DEDUP_TTL_SECONDS]
        for aid in expired:
            del self._seen[aid]
        if key in self._seen:
            return True
        self._seen[key] = now
        # Capacity eviction can admit a retry before its TTL expires.
        while len(self._seen) > self.DEDUP_MAX_ENTRIES:
            self._seen.popitem(last=False)
        return False


_MemberKey = Tuple[str, str, str]  # service URL, conversation id, sender id


class _MemberCache:
    """Validated roster accounts per mount, bounded; each hit is bound to the current activity again."""

    TTL_SECONDS = 600.0
    MAX_ENTRIES = 4096

    def __init__(self) -> None:
        self._entries: OrderedDict[_MemberKey, Tuple[float, TeamsChannelAccount]] = OrderedDict()

    def get(self, key: _MemberKey) -> Optional[TeamsChannelAccount]:
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, member = entry
        if time.monotonic() >= expires_at:
            del self._entries[key]
            return None
        return member

    def set(self, key: _MemberKey, member: TeamsChannelAccount) -> None:
        self._entries[key] = (time.monotonic() + self.TTL_SECONDS, member)
        self._entries.move_to_end(key)
        while len(self._entries) > self.MAX_ENTRIES:
            self._entries.popitem(last=False)


class _SessionConfig(NamedTuple):
    session_type: SessionType
    session_class: Type[Any]
    id_field: str
    db: Any
    has_db: bool
    is_async_db: bool


_SESSION_DISPATCH = {
    "agent": (SessionType.AGENT, AgentSession, "agent_id"),
    "team": (SessionType.TEAM, TeamSession, "team_id"),
    "workflow": (SessionType.WORKFLOW, WorkflowSession, "workflow_id"),
}


def _resolve_session_config(entity: Any, entity_type: str) -> _SessionConfig:
    session_type, session_class, id_field = _SESSION_DISPATCH[entity_type]
    db = getattr(entity, "db", None)
    return _SessionConfig(
        session_type=session_type,
        session_class=session_class,
        id_field=id_field,
        db=db,
        has_db=isinstance(db, (BaseDb, AsyncBaseDb)),
        is_async_db=isinstance(db, AsyncBaseDb),
    )


def _entity_id(entity: Any, entity_type: str) -> str:
    """The id in every session scope, which alerts look up too: the entity's id, else its name, else its type."""
    name = getattr(entity, "name", None)
    return getattr(entity, "id", None) or (name if isinstance(name, str) and name else entity_type)


_CONVERSATION_REF_KEY = "msteams_conversation_ref"


_SESSION_PAGE_SIZE = 50


def _lookup_options(db: Any, session_prefix: str) -> Dict[str, Any]:
    """`get_sessions` options for a lookup that reads session ids only, where the store takes them.

    MySQL, Mongo and SingleStore raise TypeError on `include_runs`; a store without `filter_expr` pages through all of
    the user's sessions instead of only the ones starting with `session_prefix` (case-insensitive).
    """
    parameters = inspect.signature(getattr(type(db), "get_sessions", db.get_sessions)).parameters
    options: Dict[str, Any] = {"include_runs": False} if "include_runs" in parameters else {}
    if "filter_expr" in parameters:
        options["filter_expr"] = {"op": "STARTSWITH", "key": "session_id", "value": session_prefix}
    return options


def build_conversation_ref(service_url: str, conversation_id: str, bot_identity: Optional[dict]) -> dict:
    return {
        "service_url": service_url,
        "conversation_id": conversation_id,
        "bot_identity": bot_identity,
    }


def extract_conversation_ref(session_data: Optional[dict]) -> Optional[dict]:
    if not session_data:
        return None
    ref = session_data.get(_CONVERSATION_REF_KEY)
    if not isinstance(ref, dict):
        return None
    if not ref.get("service_url") or not ref.get("conversation_id"):
        return None
    return ref


def merge_conversation_ref(session_data: Optional[dict], ref: dict) -> dict:
    """Merge the ref into a copy, preserving every other key already stored."""
    merged = dict(session_data) if session_data else {}
    merged[_CONVERSATION_REF_KEY] = ref
    return merged


async def _session_pages(
    db: Any, session_filter: Dict[str, Any], max_pages: Optional[int] = None
) -> AsyncGenerator[List[dict], None]:
    """A lookup's session rows, a page at a time, until they run out (or after `max_pages`); sync stores off the loop."""
    page = 1
    while max_pages is None or page <= max_pages:
        if isinstance(db, AsyncBaseDb):
            result = await db.get_sessions(**session_filter, limit=_SESSION_PAGE_SIZE, page=page)
        else:
            result = await asyncio.to_thread(db.get_sessions, **session_filter, limit=_SESSION_PAGE_SIZE, page=page)
        rows, total = result if isinstance(result, tuple) else (result, len(result))
        yield cast(List[dict], rows)
        if not rows or page * _SESSION_PAGE_SIZE >= total:
            return
        page += 1


async def find_chat_session(config: _SessionConfig, entity_id: str, user_id: str, scope: str) -> str:
    """The chat's newest session by creation time: the base `scope` or a `/new` reset of it."""
    if not config.has_db:
        return scope
    try:
        session_filter = dict(
            session_type=config.session_type,
            user_id=user_id,
            component_id=entity_id,
            # created_at, not updated_at: upsert rewrites updated_at on every
            # save, so a run still in flight when `/new` arrives re-stamps the
            # old session to that same second and re-entrenches it.
            sort_by="created_at",
            sort_order="desc",
            deserialize=False,
            **_lookup_options(config.db, scope),
        )
        newest: Optional[Tuple[int, str]] = None
        pages = _session_pages(config.db, session_filter)
        try:
            async for rows in pages:
                for row in rows:
                    created_at, candidate = row["created_at"], row["session_id"]
                    if newest is not None and created_at < newest[0]:
                        break
                    # The store's prefix filter ignores case and the boundary after the chat's id
                    if candidate == scope or candidate.startswith(scope + ":"):
                        # Reset IDs sort chronologically among same-second rows, even across pages.
                        newest = max(newest, (created_at, candidate)) if newest else (created_at, candidate)
                if newest and rows and rows[-1]["created_at"] < newest[0]:
                    break
        finally:
            await pages.aclose()
        return newest[1] if newest is not None else scope
    except Exception as e:
        log_warning(f"MSTeams: session lookup failed, using default: {_format_exception(e)}", exc_info=False)
        return scope


async def find_conversation_ref(
    db: Any, entity_type: str, entity_id: str, user_id: str, max_pages: int
) -> Tuple[Optional[dict], bool]:
    """The newest saved personal-chat reference among the user's sessions of this entity, and whether any were found."""
    session_filter = dict(
        session_type=_SESSION_DISPATCH[entity_type][0],
        user_id=user_id,
        component_id=entity_id,
        deserialize=False,
        # created_at, not updated_at: upsert rewrites updated_at on every save,
        # which lets a write to an older session float it above the current one.
        sort_by="created_at",
        sort_order="desc",
        # Only this interface's sessions can hold a chat reference, so API runs and others are skipped
        **_lookup_options(db, f"msteams:{entity_id}:"),
    )
    saw_sessions = False
    pages = _session_pages(db, session_filter, max_pages)
    try:
        async for rows in pages:
            saw_sessions |= bool(rows)
            for session in rows[:_SESSION_PAGE_SIZE]:
                data = session.get("session_data")
                if isinstance(data, str):
                    data = json.loads(data)
                ref = extract_conversation_ref(data)
                if ref:
                    return ref, saw_sessions
    finally:
        await pages.aclose()
    return None, saw_sessions


async def start_new_session(config: _SessionConfig, entity_id: str, user_id: str, scope: str) -> None:
    """Save a fresh session for the chat; the next message finds it as the newest."""
    clock = time_ns()
    new_session_id = f"{scope}:{clock // 1_000_000:013d}{uuid4().hex[:4]}"
    now = clock // 1_000_000_000
    session_fields = dict(user_id=user_id, created_at=now, updated_at=now)
    session_fields[config.id_field] = entity_id
    session = config.session_class(session_id=new_session_id, **session_fields)
    if config.is_async_db:
        await config.db.upsert_session(session)
    else:
        await asyncio.to_thread(config.db.upsert_session, session)


async def save_conversation_ref(entity: Any, config: _SessionConfig, session_id: str, user_id: str, ref: dict) -> None:
    """Save the personal chat's reference on the run's session, for alerts; best effort."""
    if not config.has_db:
        log_debug("MSTeams: alerts require a local session store")
        return
    get_session = getattr(entity, "aget_session", None)
    save_session = getattr(entity, "asave_session", None)
    entity_store = (get_session, save_session) if callable(get_session) and callable(save_session) else None
    db = config.db
    lookup = dict(session_id=session_id, session_type=config.session_type, user_id=user_id)
    try:
        if entity_store is not None:
            current = await entity_store[0](session_id=session_id)
        elif config.is_async_db:
            current = await db.get_session(**lookup)
        else:
            current = await asyncio.to_thread(db.get_session, **lookup)
        if current is None or (entity_store is None and not isinstance(current, config.session_class)):
            log_debug("MSTeams: no persisted session for alert reference")
        elif extract_conversation_ref(current.session_data) != ref:
            current.session_data = merge_conversation_ref(current.session_data, ref)
            if entity_store is not None:
                await entity_store[1](current)
            elif config.is_async_db:
                await db.upsert_session(current)
            else:
                await asyncio.to_thread(db.upsert_session, current)
    except Exception as e:
        log_warning(
            f"MSTeams: could not persist conversation reference (non-fatal): {_format_exception(e)}", exc_info=False
        )
