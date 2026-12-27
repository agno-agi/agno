import asyncio
import inspect
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, Dict, List, NamedTuple, Optional, Set, Tuple, Type, cast
from uuid import uuid4
from weakref import WeakValueDictionary

from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.os.interfaces.msteams.helpers import TeamsChannelAccount
from agno.session.agent import AgentSession
from agno.session.team import TeamSession
from agno.session.workflow import WorkflowSession
from agno.utils.string import generate_id_from_name

_SESSION_DISPATCH = {
    "agent": (SessionType.AGENT, AgentSession, "agent_id"),
    "team": (SessionType.TEAM, TeamSession, "team_id"),
    "workflow": (SessionType.WORKFLOW, WorkflowSession, "workflow_id"),
}

_SESSION_PAGE_SIZE = 50


class ActivityDeduplicator:
    """Bounded, best-effort deduplication per process; another worker may run a retry again."""

    # Outlives the Bot Connector's redelivery of an activity it got no answer for
    DEDUP_TTL_SECONDS: float = 600.0
    DEDUP_MAX_ENTRIES: int = 4096

    def __init__(self) -> None:
        self._seen: OrderedDict[Tuple[str, str], float] = OrderedDict()

    def is_duplicate(self, conversation_id: str, activity_id: str) -> bool:
        key = (conversation_id, activity_id)
        now = time.monotonic()
        expired = [seen_key for seen_key, ts in self._seen.items() if now - ts > self.DEDUP_TTL_SECONDS]
        for seen_key in expired:
            del self._seen[seen_key]
        if key in self._seen:
            return True
        self._seen[key] = now
        # Capacity eviction can admit a retry before its TTL expires
        while len(self._seen) > self.DEDUP_MAX_ENTRIES:
            self._seen.popitem(last=False)
        return False


_MemberKey = Tuple[str, str, str]  # service URL, conversation id, sender id


class MemberCache:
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


@dataclass
class MSTeamsState:
    """What one interface remembers between activities, kept when its routes are built again."""

    deduplicator: ActivityDeduplicator = field(default_factory=ActivityDeduplicator)
    member_cache: MemberCache = field(default_factory=MemberCache)
    # One turn at a time per personal chat in this process; an entry goes once no turn holds or waits on it
    turns: "WeakValueDictionary[str, asyncio.Lock]" = field(default_factory=WeakValueDictionary)
    # Runs whose Submit is being handled in this process; one continuation each
    claims: Set[str] = field(default_factory=set)


class _SessionConfig(NamedTuple):
    session_type: SessionType
    session_class: Type[Any]
    id_field: str
    db: Any
    has_db: bool
    is_async_db: bool


def resolve_session_config(entity: Any, entity_type: str) -> _SessionConfig:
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


def resolve_entity_id(entity: Any, entity_type: str) -> str:
    """The id in every session scope: the entity's id, else the id its name gives it."""
    name = getattr(entity, "name", None)
    return getattr(entity, "id", None) or (
        generate_id_from_name(name) if isinstance(name, str) and name else entity_type
    )


def _lookup_options(config: _SessionConfig, entity_id: str, user_id: str, session_prefix: str) -> Dict[str, Any]:
    """`get_sessions` options for the user's sessions of the entity, newest first, without runs where the store allows.

    MySQL, Mongo and SingleStore raise TypeError on `include_runs`; a store without `filter_expr` returns all of the
    user's sessions instead of only the ones starting with `session_prefix` (case-insensitive).
    """
    parameters = inspect.signature(getattr(type(config.db), "get_sessions", config.db.get_sessions)).parameters
    options: Dict[str, Any] = dict(
        session_type=config.session_type,
        user_id=user_id,
        component_id=entity_id,
        # created_at, not updated_at: upsert rewrites updated_at on every save
        sort_by="created_at",
        sort_order="desc",
        deserialize=False,
    )
    if "include_runs" in parameters:
        options["include_runs"] = False
    if "filter_expr" in parameters:
        options["filter_expr"] = {"op": "STARTSWITH", "key": "session_id", "value": session_prefix}
    return options


async def _session_pages(db: Any, session_filter: Dict[str, Any]) -> AsyncGenerator[List[dict], None]:
    """A lookup's session rows, a page at a time until they run out; sync stores off the loop."""
    # A store without `filter_expr` pages in memory, so one unpaginated read, as `search_sessions` does
    paging = "filter_expr" in session_filter
    page = 1
    while True:
        page_options: Dict[str, Any] = dict(limit=_SESSION_PAGE_SIZE, page=page) if paging else {}
        if isinstance(db, AsyncBaseDb):
            result = await db.get_sessions(**session_filter, **page_options)
        else:
            result = await asyncio.to_thread(db.get_sessions, **session_filter, **page_options)
        rows, total = result if isinstance(result, tuple) else (result, len(result))
        yield cast(List[dict], rows)
        if not paging or not rows or page * _SESSION_PAGE_SIZE >= total:
            return
        page += 1


async def find_chat_session(config: _SessionConfig, entity_id: str, user_id: str, scope: str) -> str:
    """The chat's newest session by creation time: the base `scope` or a `/new` reset of it; a store error is raised."""
    if not config.has_db:
        return scope
    newest: Optional[Tuple[int, str]] = None
    async for rows in _session_pages(config.db, _lookup_options(config, entity_id, user_id, scope)):
        for row in rows:
            created_at, candidate = row["created_at"], row["session_id"]
            if newest is not None and created_at < newest[0]:
                break
            # Exact match: a prefix filter ignores case and the chat id's boundary, and some stores have none
            if candidate == scope or candidate.startswith(scope + ":"):
                # Reset IDs sort chronologically among same-second rows, even across pages
                newest = max(newest, (created_at, candidate)) if newest else (created_at, candidate)
        if newest and rows and rows[-1]["created_at"] < newest[0]:
            break
    if newest is not None:
        return newest[1]
    # The base session can belong to an earlier id of this sender, which this one can neither read nor extend
    lookup = dict(session_id=scope, session_type=config.session_type, deserialize=False, runs_limit=1)
    if config.is_async_db:
        base = await config.db.get_session(**lookup)
    else:
        base = await asyncio.to_thread(config.db.get_session, **lookup)
    if base is not None and base.get("user_id") != user_id:
        return await start_new_session(config, entity_id, user_id, scope)
    return scope


async def start_new_session(config: _SessionConfig, entity_id: str, user_id: str, scope: str) -> str:
    """Save a fresh session for the chat, which the next message finds as the newest, and return its id."""
    clock = time.time_ns()
    new_session_id = f"{scope}:{clock // 1_000_000:013d}{uuid4().hex[:4]}"
    now = clock // 1_000_000_000
    session = config.session_class(
        session_id=new_session_id, user_id=user_id, created_at=now, updated_at=now, **{config.id_field: entity_id}
    )
    if config.is_async_db:
        await config.db.upsert_session(session)
    else:
        await asyncio.to_thread(config.db.upsert_session, session)
    return new_session_id
