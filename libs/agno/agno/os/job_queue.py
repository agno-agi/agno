"""AgentOS job queue wiring.

Interprets ``QueueConfig`` (pure data, from ``agno.job_queue.config``) and wires
the corresponding runtime pieces, including the DB-backed queue worker
(durable acceptance, claim/lease, heartbeats, sweep, crash recovery).
"""

import asyncio
import contextlib
import inspect
import time
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Optional, Protocol, Sequence, Tuple, Union

from agno.job_queue.config import QueueConfig, RedisCoordination
from agno.utils.log import log_debug, log_error, log_info, log_warning

if TYPE_CHECKING:
    from agno.agent import Agent, AgentFactory, RemoteAgent
    from agno.agent.protocol import AgentProtocol
    from agno.db.base import AsyncBaseDb, BaseDb
    from agno.run.base import CancellationStage, RunErrorCause
    from agno.run.status_persist import RunPersistOutcome
    from agno.team import RemoteTeam, Team, TeamFactory
    from agno.workflow import RemoteWorkflow, Workflow, WorkflowFactory

    # A component a ticket can name: what the run endpoints resolve.
    QueueableComponent = Union[Agent, RemoteAgent, AgentProtocol, Team, RemoteTeam, Workflow, RemoteWorkflow]
    # An entry of an AgentOS code registry (os.agents / os.teams / os.workflows).
    RegisteredComponent = Union[QueueableComponent, AgentFactory, TeamFactory, WorkflowFactory]


class UnbuildableComponent:
    """A ticket's component exists but cannot be built (its factory raised).

    ``row_handle`` reaches the run rows without building the component, so the
    worker and the sweep can still terminalize the run instead of leaving it
    PENDING. ``permanent`` failures (FactoryError: bad input, refused claims,
    a read of ctx.request) fail the run now; others take the retry budget.
    """

    def __init__(self, reason: str, row_handle: "QueueableComponent", permanent: bool):
        self.reason = reason
        self.row_handle = row_handle
        self.permanent = permanent


class ComponentResolver(Protocol):
    """Resolves the component a ticket names. ``scope`` is passed only for
    tickets that carry one (see ``queue_scope``); the result may be sync or
    awaitable."""

    def __call__(
        self, component_type: str, component_id: str, scope: Optional[Dict[str, Any]] = ...
    ) -> Union[
        Optional[Union["QueueableComponent", UnbuildableComponent]],
        Awaitable[Optional[Union["QueueableComponent", UnbuildableComponent]]],
    ]: ...


def apply_queue_config(config: QueueConfig) -> None:
    """Apply a QueueConfig to the process.

    Sets the background concurrency cap, and - when ``config.redis`` is given -
    wires the cross-container transports (cancellation manager, steering manager
    and event stream) from shared Redis clients. Transports are only wired over
    the never explicitly-set process defaults: any backend installed via
    ``set_event_stream``/``set_cancellation_manager``/``set_steering_manager``
    (including an in-memory one, e.g. a test double) is never replaced, so
    granular configuration always wins.
    """
    from agno.run.concurrency import set_background_max_concurrency

    # None = not explicitly configured: leave the process setting alone
    # (AGNO_BACKGROUND_MAX_CONCURRENCY env var or the library default)
    if config.max_concurrency is not None:
        set_background_max_concurrency(config.max_concurrency)

    if config.redis is not None:
        _apply_coordination(config.redis)


def _apply_coordination(redis: Union[str, RedisCoordination]) -> None:
    coordination = RedisCoordination(url=redis) if isinstance(redis, str) else redis

    try:
        from redis import Redis as SyncRedis
        from redis.asyncio import Redis as AsyncRedis
    except ImportError as e:
        raise ImportError("`redis` not installed. QueueConfig.redis requires it: `pip install redis`") from e

    url = coordination.url
    if coordination.sync_client is not None and coordination.async_client is not None:
        sync_client = coordination.sync_client
        async_client = coordination.async_client
    else:
        if url is None:
            # Unreachable: RedisCoordination.__post_init__ validates this
            raise ValueError("RedisCoordination requires either url or both clients")
        sync_client = SyncRedis.from_url(url)
        async_client = AsyncRedis.from_url(url)

    # Control in: distributed cancellation. Never clobber an explicitly
    # configured manager - the explicit-set flag is the authority, because an
    # explicitly passed in-memory manager (or subclass, e.g. a test double) is
    # indistinguishable by type from the default it replaced.
    from agno.run.cancel import cancellation_manager_explicitly_set, set_cancellation_manager
    from agno.run.cancellation_management.redis_cancellation_manager import RedisRunCancellationManager

    cancellation_wired = False
    cancellation_prefix = (
        f"{coordination.key_prefix}:run:cancellation:" if coordination.key_prefix else "agno:run:cancellation:"
    )
    if not cancellation_manager_explicitly_set():
        set_cancellation_manager(
            RedisRunCancellationManager(
                redis_client=sync_client, async_redis_client=async_client, key_prefix=cancellation_prefix
            )
        )
        cancellation_wired = True
        log_debug("Queue coordination: Redis cancellation manager configured")
    else:
        log_debug("Queue coordination: keeping explicitly configured cancellation manager")

    # Control in: steering, on the same Redis and under the same rule.
    from agno.run.steer import set_steering_manager, steering_manager_explicitly_set
    from agno.run.steering_management.redis_steering_manager import RedisRunSteeringManager

    if not steering_manager_explicitly_set():
        steering_prefix = (
            f"{coordination.key_prefix}:run:steering:" if coordination.key_prefix else "agno:run:steering:"
        )
        set_steering_manager(
            RedisRunSteeringManager(
                redis_client=sync_client, async_redis_client=async_client, key_prefix=steering_prefix
            )
        )
        log_debug("Queue coordination: Redis steering manager configured")
    else:
        log_debug("Queue coordination: keeping explicitly configured steering manager")

    # Events out: Redis event stream. Same rule: only the never-explicitly-set
    # process default is replaced.
    from agno.os.event_streams import RedisEventStream, event_stream_explicitly_set, set_event_stream

    event_stream_wired = False
    stream_prefix = f"{coordination.key_prefix}:os:events:" if coordination.key_prefix else "agno:os:events:"
    if not event_stream_explicitly_set():
        set_event_stream(RedisEventStream(async_client, key_prefix=stream_prefix))
        event_stream_wired = True
        log_debug("Queue coordination: Redis event stream configured")
    else:
        log_debug("Queue coordination: keeping explicitly configured event stream")

    # The premise of queue.redis is that BOTH transports ride the same
    # Redis. Wiring only one (the other was custom-configured) can split them
    # across different instances - cancellation-in on one Redis, events-out on
    # another. Legitimate for advanced setups, but loud so it is never an
    # accident.
    if cancellation_wired != event_stream_wired:
        skipped = "cancellation manager" if not cancellation_wired else "event stream"
        log_warning(
            f"queue.redis wired only one transport: the {skipped} keeps its explicitly "
            "configured backend. If that backend targets a different Redis, cancellation and "
            "event streaming will operate on different instances - make sure this is intended."
        )


# ---------------------------------------------------------------------------
# Durable queue: worker
# ---------------------------------------------------------------------------

# Default timeout (in seconds) when stopping the worker
_DEFAULT_STOP_TIMEOUT = 30
# How often the worker retires sandbox computers kept warm past their window.
_WARM_SWEEP_SECONDS = 180.0
# How long a ticket handed back because its agent was busy waits before it is claimed again.
_BUSY_RETRY_SECONDS = 5
# What a run failed for a lost worker shows as its reply. The operator detail stays on the ticket.
WORKER_LOST_REPLY = (
    "This message was not answered because the server stopped or restarted while it was being worked on."
)


def resolve_stop_timeout(config: QueueConfig) -> int:
    """The drain timeout queue_lifespan hands the worker.

    An explicit config.stop_timeout_seconds was already validated strictly
    below lock_grace_seconds at construction. None means the worker default,
    clamped below the lease grace - so every lock_grace the config validator
    accepts also boots (3..30 used to pass validation and then die at
    lifespan startup on the worker's stop_timeout < lock_grace invariant).
    """
    if config.stop_timeout_seconds is not None:
        return config.stop_timeout_seconds
    return min(_DEFAULT_STOP_TIMEOUT, max(1, config.lock_grace_seconds - 1))


# The replica's active queue worker, set by queue_lifespan. Exists for
# continue doors that have no Request/app in scope (MCP tools, AG-UI resume,
# Slack HITL) but still must pass the inline-door admission gate - a durable
# ticket owns its run's continuation regardless of which public interface
# the continue arrives through. One worker per process in the standard
# deployment; with multiple AgentOS apps in one process the last-started
# lifespan wins (a foreign store's get_job simply misses -> gate allows,
# identical to pre-gate behavior).
_active_queue_worker: Optional["QueueWorker"] = None


def set_active_queue_worker(worker: Optional["QueueWorker"]) -> None:
    global _active_queue_worker
    _active_queue_worker = worker


def get_active_queue_worker() -> Optional["QueueWorker"]:
    return _active_queue_worker


class _SyncStoreAdapter:
    """Awaitable facade over a sync queue store (e.g. the sync PostgresDb).

    The worker and router always await the contract methods; sync stores run
    their calls in a thread so the event loop stays free."""

    def __init__(self, store: Any):
        self._store = store

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._store, name)
        if not callable(attr):
            return attr

        async def _call(*args: Any, **kwargs: Any) -> Any:
            return await asyncio.to_thread(attr, *args, **kwargs)

        return _call


def normalize_idempotency_key(raw: Any) -> Any:
    """Seam-side normalization of the Idempotency-Key header: empty means no
    key; oversized keys 422 up front (they land in a uniquely-indexed column -
    a multi-KB key would surface as a btree ProgramLimitExceeded 500)."""
    if not raw:
        return None
    if len(raw) > 512:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="Idempotency-Key must be at most 512 characters")
    return raw


# Ticket statuses -> the API's RunStatus vocabulary. ONE mapping for every
# surface that answers from a ticket (poll fallback, duplicate-202 bodies):
# the API has no "FAILED" (RunStatus.error.value is "ERROR") and no "QUEUED",
# and a client switch on status must never see a value the run endpoints
# cannot also produce.
_TICKET_STATUS_TO_API = {
    "queued": "PENDING",
    "running": "RUNNING",
    "paused": "PAUSED",
    "completed": "COMPLETED",
    "failed": "ERROR",
    "cancelled": "CANCELLED",
}


def ticket_status_to_api(ticket_status: str) -> Optional[str]:
    """Map a queue-ticket status to the API's run-status vocabulary.

    None for unknown statuses - callers decide their own fallback (the poll
    fallback keeps its 404; the duplicate-202 branches pass the raw value
    through rather than inventing a mapping for a store bug).
    """
    return _TICKET_STATUS_TO_API.get(ticket_status)


def ensure_duplicate_matches_component(
    existing: Dict[str, Any], component_type: str, component_id: Any, version: Optional[int] = None
) -> None:
    """Refuse an Idempotency-Key duplicate that belongs to a different component.

    The dedup namespace is (idempotency_key, user_id) only, so a key reused on
    another component's submit route - or with another explicitly pinned
    VERSION of the same component - would otherwise be answered with the
    ORIGINAL run - a 202 (or live stream attach) whose ids then 404 through
    this route's poll endpoint, because the ticket poll fallback does enforce
    component identity. Idempotency keys retry the same submission; they never
    alias a different one.

    ``version`` is the caller's explicit pin, compared against the pin the
    original submission made - not the effective version the ticket executes.
    An unpinned retry after a publish is still the identical submission and
    must return the original run.

    The response deliberately omits the original ticket's identity: in
    unauthenticated deployments the key namespace is shared across clients,
    and the mismatch detail belongs in server logs, not on the wire.
    """
    existing_pin = ((existing.get("payload") or {}).get("scope") or {}).get("pinned")
    if (
        existing.get("component_type") == component_type
        and existing.get("component_id") == component_id
        and existing_pin == version
    ):
        return
    from fastapi import HTTPException

    log_warning(
        f"Idempotency-Key reuse across components: key on ticket "
        f"{existing.get('component_type')}/{existing.get('component_id')} (version {existing_pin}) was replayed "
        f"against {component_type}/{component_id} (version {version}); refusing with 409"
    )
    raise HTTPException(
        status_code=409,
        detail="Idempotency-Key was already used by a different component; "
        "reuse a key only to retry the identical submission",
    )


def payload_is_queueable(payload: Any) -> bool:
    """True when the job payload survives a JSON round-trip as-is.

    The queue stores payloads in JSONB / Redis JSON strings, and a worker on
    another replica reconstructs the run from them. Values that plain JSON
    cannot carry (media BaseModel instances, dynamically-built output_schema
    classes, arbitrary objects in kwargs) would either fail the enqueue INSERT
    or come back as lossy strings - such submissions must fall back to the
    non-durable path instead of 500ing or corrupting the run.

    allow_nan=False: Python's json serializes NaN/Infinity by default, but
    they are NOT valid JSON - Postgres JSONB rejects them at INSERT, so a
    NaN-carrying payload would pass this gate and then 500 the submit, the
    exact failure the gate exists to prevent."""
    import json as _json

    try:
        _json.dumps(payload, allow_nan=False)
        return True
    except (TypeError, ValueError):
        return False


def store_serializes_sessions(store: Any) -> bool:
    """True when the queue store runs a session's marked tickets one at a time, in order."""
    return getattr(store, "serializes_sessions", False) is True


def _new_queued_run_id() -> str:
    """Allocate an ordinary run id, preserving a trusted Task attempt identity."""
    from agno.company.execution import _queued_run_id

    return _queued_run_id()


def _stamp_job_context(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Record the submitting caller and schedule for this turn of a durable run."""
    from agno.run.authorization import stamp_authorization
    from agno.run.schedule import SCHEDULE_ID_KEY, current_schedule_id

    stamped = stamp_authorization(payload, include_trusted=True)
    stamped.pop(SCHEDULE_ID_KEY, None)
    schedule_id = current_schedule_id()
    if schedule_id is not None:
        stamped[SCHEDULE_ID_KEY] = schedule_id
    return stamped


async def aenqueue_ticket(queue_worker: Any, job: Dict[str, Any], component: Any = None) -> Dict[str, Any]:
    """Accept a ticket, marking it for per-session order when queue_per_session is on.

    A component that sets one_turn_per_session is always marked: a second concurrent turn
    on its session fails instead of waiting, so its order cannot depend on the flag."""
    job = {**job, "payload": _stamp_job_context(job.get("payload") or {})}
    from agno.company.execution import _enqueue_ticket

    config = queue_worker.config
    if config.queue_per_session or getattr(component, "one_turn_per_session", False) is True:
        job = {**job, "payload": {**(job.get("payload") or {}), "serialize_session": True}}
    return await _enqueue_ticket(queue_worker, job)


async def aattach_waiting_on(queue_worker: Any, run_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """Name the run a PENDING run waits behind in its session, when the store can tell."""
    lookup = getattr(queue_worker.store, "session_blocker", None) if queue_worker is not None else None
    if lookup is None or body.get("status") != "PENDING":
        return body
    try:
        waiting_on = await lookup(run_id)
    except Exception as e:
        log_debug(f"Could not resolve the session blocker of queued run {run_id}: {e}")
        return body
    if waiting_on is not None:
        body["waiting_on"] = waiting_on
    return body


async def areport_live_ticket(queue_worker: Any, run_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """Report a failed run as PENDING or RUNNING while its ticket still has work to do, such as a retry."""
    if queue_worker is None or body.get("status") != "ERROR":
        return body
    try:
        job = await queue_worker.store.get_job(run_id)
    except Exception as e:
        log_debug(f"Could not read the ticket of failed run {run_id}: {e}")
        return body
    if job is None or job.get("job_type", "run") != "run" or job.get("status") not in ("queued", "running"):
        return body
    live = {**body, "status": ticket_status_to_api(job["status"])}
    live.pop("error_cause", None)
    return live


def _is_component_factory(candidate: "RegisteredComponent") -> bool:
    from agno.agent.factory import AgentFactory
    from agno.team.factory import TeamFactory
    from agno.workflow.factory import WorkflowFactory

    return isinstance(candidate, (AgentFactory, TeamFactory, WorkflowFactory))


def component_is_queueable(
    component: Optional["QueueableComponent"],
    component_id: str,
    registry: Optional[Sequence["RegisteredComponent"]],
    db: Optional[Union["BaseDb", "AsyncBaseDb"]],
) -> bool:
    """True when the durable worker can re-resolve ``component`` at claim time.

    Three sources exist, mirroring the HTTP resolution order:
    - a code-registered instance resolves from the registry.
    - a code-registered factory is invoked again by the worker from the
      request context the door stamps on the ticket (``factory_queue_scope``):
      user, session, validated input and trusted claims. The raw request
      object is the only part of the context that does not ride the ticket.
    - an off-registry component (created through the components API, or a
      version-pinned load) was rehydrated from the AgentOS db at accept
      time. The worker replays that load from the scope stamped on the
      ticket (owner user_id + version), so it is queueable whenever the
      AgentOS has a db to replay it from.
    """
    if component is None:
        return False
    for candidate in registry or []:
        if getattr(candidate, "id", None) == component_id:
            return True
    from agno.db.base import BaseDb

    # The db loaders rehydrate only from a sync BaseDb
    return isinstance(db, BaseDb)


def queue_scope(
    user_id: Optional[str], version: Optional[int], pinned: Optional[int] = None, source: str = "db"
) -> Dict[str, Any]:
    """The resolution scope a ticket carries so the worker resolves the SAME
    component the accepting endpoint did: where it came from (``registry``,
    ``factory`` or ``db``), the owner scope that gated a db-backed component,
    the version it executes, and the version the caller explicitly pinned
    (None when unpinned). Authorization (ownership, draft preview) happened at
    the door; the worker only replays the resolution, never re-decides it."""
    return {"user_id": user_id, "version": version, "pinned": pinned, "source": source}


def factory_queue_scope(
    state: Any,
    user_id: Optional[str],
    session_id: Optional[str],
    factory_input: Any,
    pinned: Optional[int] = None,
) -> Dict[str, Any]:
    """The scope a factory-backed submission carries: the request context the
    door handed the factory, minus the raw request object, so the worker can
    invoke the factory again at claim time and build the same component.

    ``state`` is the request state the auth middleware populated, or any
    object exposing ``claims`` and ``scopes`` the same way (the WebSocket door
    builds one from its connection context). Claims and scopes are copied from
    there, never from the client frame, so the rebuilt ``TrustedContext``
    holds exactly what the door's did. ``factory_input`` is the raw JSON
    string the door already parsed and validated, or the parsed object
    itself; an unparsable value is carried as None rather than refusing a
    submission the door accepted. The context is round-tripped through JSON
    so every queue store can hold it."""
    import json as _json

    parsed_input: Any = factory_input
    if isinstance(factory_input, str):
        try:
            parsed_input = _json.loads(factory_input)
        except (TypeError, ValueError):
            parsed_input = None
    claims = getattr(state, "claims", None) or {}
    scopes = getattr(state, "scopes", None) or ()
    context = {
        "user_id": user_id,
        "session_id": session_id,
        "input": parsed_input if isinstance(parsed_input, dict) else None,
        "claims": claims if isinstance(claims, dict) else dict(claims),
        "scopes": sorted(str(s) for s in scopes),
    }
    scope = queue_scope(user_id, None, pinned=pinned, source="factory")
    scope["context"] = _json.loads(_json.dumps(context, default=str, allow_nan=False))
    return scope


def resolve_queue_scope(
    component_id: str,
    registry: Optional[Sequence["RegisteredComponent"]],
    db: Optional[Union["BaseDb", "AsyncBaseDb"]],
    user_id: Optional[str],
    version: Optional[int],
    *,
    state: Any = None,
    context_user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    factory_input: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the ticket scope with a CONCRETE version for db-backed components.

    An unpinned submission resolves the component's current version at the
    door and validates the input against it. Stamping ``version: None`` would
    let the worker resolve current_version AGAIN at claim time, so a version
    published while the ticket waited would execute a config the door never
    validated. Registry components ignore versions; a db read failure leaves
    ``None`` (the worker then resolves current, the pre-existing behaviour)
    rather than refusing the submission.

    A factory entry stamps the request context instead (``state``,
    ``context_user_id``, ``session_id``, ``factory_input``): the worker
    rebuilds it and invokes the factory again. ``context_user_id`` is the
    user the door passed to the factory, which may differ from the owner
    ``user_id`` that scopes db reads.

    Call it only on the durable branch, right before the enqueue: it reads the
    component row, and the closer that read is to the door's own resolution,
    the smaller the window for a publish to land between them.
    """
    for candidate in registry or []:
        if getattr(candidate, "id", None) != component_id:
            continue
        if _is_component_factory(candidate):
            return factory_queue_scope(state, context_user_id, session_id, factory_input, pinned=version)
        return queue_scope(user_id, version, pinned=version, source="registry")
    effective = version
    if effective is None and db is not None:
        from agno.db.base import BaseDb

        if isinstance(db, BaseDb):
            try:
                row = db.get_component(component_id=component_id)
                current = row.get("current_version") if isinstance(row, dict) else None
                if isinstance(current, int):
                    effective = current
            except Exception as e:
                log_debug(f"Could not pin the current version of {component_id} on the queue ticket: {e}")
    return queue_scope(user_id, effective, pinned=version, source="db")


async def aresolve_factory_from_scope(
    factory: Any, component_type: str, context: Optional[Dict[str, Any]]
) -> Optional[Union["QueueableComponent", UnbuildableComponent]]:
    """Invoke a registered factory with the request context a ticket carries.

    Mirrors the HTTP door: the factory sees the same user, session, validated
    input and trusted claims. No request exists at claim time, so
    ``ctx.request`` is a QueuedRequest whose attribute reads raise
    FactoryContextRequired. A factory that cannot build returns an
    UnbuildableComponent rather than executing a component the door never
    validated, so the run is terminalized instead of left PENDING."""
    from agno.agent import Agent
    from agno.factory import FactoryError, QueuedRequest, RequestContext, TrustedContext
    from agno.os.utils import factory_row_handle
    from agno.team import Team
    from agno.workflow import Workflow

    expected = {"agent": Agent, "team": Team, "workflow": Workflow}.get(component_type)
    if expected is None:
        return None
    if not isinstance(context, dict):
        reason = "the queued ticket carries no factory request context"
        log_error(f"Job queue: factory {component_type}/{factory.id}: {reason}")
        return UnbuildableComponent(reason, factory_row_handle(factory), permanent=True)
    claims = context.get("claims") or {}
    ctx = RequestContext(
        user_id=context.get("user_id"),
        session_id=context.get("session_id"),
        request=QueuedRequest(),
        input=context.get("input"),
        trusted=TrustedContext(claims=claims, scopes=frozenset(context.get("scopes") or ())),
    )
    try:
        return await factory.resolve_async(ctx, expected_type=expected)
    except FactoryError as e:
        log_error(f"Job queue: factory {component_type}/{factory.id} refused the queued request context: {e}")
        return UnbuildableComponent(f"Factory could not build the component: {e}", factory_row_handle(factory), True)
    except Exception as e:
        log_error(f"Job queue: factory {component_type}/{factory.id} failed at claim time: {e}")
        return UnbuildableComponent(f"Factory failed to build the component: {e}", factory_row_handle(factory), False)


def resolve_queue_store(config: QueueConfig, default_db: Any) -> Any:
    """Resolve the queue store for a durable QueueConfig.

    Preference order: config.db override, then the AgentOS db (zero extra
    infrastructure). The store must implement the job-queue contract
    (claim_job etc. — the Postgres adapters do; see
    agno.job_queue.store.InMemoryQueueStore for the contract reference).
    Sync stores (e.g. the sync PostgresDb) are wrapped so their contract
    methods can be awaited; calls run in a thread.
    """
    import inspect

    store = config.db if config.db is not None else default_db
    claim = getattr(store, "claim_job", None) if store is not None else None
    if callable(claim):
        # Validate the WHOLE contract up front: a store missing one method
        # would otherwise surface as an AttributeError deep inside the worker
        required = (
            "enqueue_job",
            "claim_job",
            "heartbeat_jobs",
            "complete_job",
            "retry_or_fail_job",
            "cancel_job",
            "continue_job",
            "settle_paused_job",
            "sweep_exhausted_jobs",
            "acquire_sweep",
            "settle_swept_job",
            "get_job",
            "count_queued_jobs",
        )
        missing = [m for m in required if not callable(getattr(store, m, None))]
        if missing:
            raise ValueError(
                f"Queue store {type(store).__name__} implements claim_job but is missing "
                f"contract methods: {', '.join(missing)}"
            )
        # RedisCluster pipelines are non-transactional and their watch()
        # raises RedisClusterException (not WatchError), which would escape
        # the store's CAS loops into the worker poll loop. Reject up front
        # with a clear error instead of failing confusingly at runtime.
        client_type = type(getattr(store, "redis_client", None)).__name__
        if client_type == "RedisCluster":
            raise ValueError(
                "The Redis queue store requires a non-cluster Redis client: WATCH/MULTI "
                "transactions are not supported on RedisCluster pipelines. Use a standalone "
                "Redis (or Valkey) instance for the job queue, or a Postgres db."
            )
        # Loud-degrade rule: the last place a weaker guarantee could pass
        # quietly. Redis ticket durability is persistence-config-dependent.
        if type(store).__name__ == "RedisDb":
            log_warning(
                "Job queue tickets are stored on Redis: acceptance durability depends on "
                "Redis persistence configuration (use AOF appendfsync everysec/always for "
                "Postgres-grade guarantees; default RDB snapshotting can lose recently "
                "accepted jobs on a Redis crash)."
            )
        if inspect.iscoroutinefunction(claim):
            return store
        return _SyncStoreAdapter(store)
    raise ValueError(
        "QueueConfig(durable=True) requires a queue store implementing the job queue "
        f"contract (claim_job etc.); got {type(store).__name__ if store is not None else None}. "
        "Use a Postgres or Redis db, or pass a conforming store via queue.db. "
        "Silently degrading a durability promise is not an option; for a non-durable queue "
        "set durable=False (or use InMemoryQueueStore explicitly in tests)."
    )


def _lease_lost(job_id: str) -> bool:
    from agno.run.concurrency import get_worker_ownership

    ownership = get_worker_ownership(job_id)
    return ownership is not None and ownership.cancellation_cause == "lease_lost"


def _epoch_text(epoch: Any) -> str:
    if not isinstance(epoch, (int, float)):
        return "an unknown time"
    from datetime import datetime, timezone

    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")


class QueueWorker:
    """Claims and executes durable queue jobs.

    One worker per AgentOS replica. SKIP LOCKED claiming arbitrates between
    replicas with zero coordination. The worker also:
    - heartbeats its in-flight jobs (lock_grace stays small without live runs
      being reclaimed) - from a dedicated thread on sync-wrapped stores, so a
      run blocking the event loop cannot starve its own lease,
    - sweeps exhausted stale jobs to failed, persisting the terminal error on
      the run row FIRST so pollers never see a stuck RUNNING run,
    - enforces the per-run timeout,
    - drains on stop: in-flight runs get stop_timeout to finish, stragglers
      are cancelled and requeued/failed via the fenced retry path,
    - wakes on local enqueue: the replica that accepts a submission claims
      it on the spot instead of waiting out the poll tick (see wake()).
    """

    def __init__(
        self,
        store: Any,
        resolve_component: ComponentResolver,
        config: QueueConfig,
        worker_id: Optional[str] = None,
        stop_timeout: int = _DEFAULT_STOP_TIMEOUT,
        auto_provision: bool = True,
        authorization_app: Any = None,
    ) -> None:
        from uuid import uuid4

        self.authorization_app = authorization_app
        self._company_db: Any = None
        self._company_schedule_db: Any = None
        self._sandbox_agents: List[Any] = []
        self._resolve_eval_suite_handles: Optional[Callable[[], Tuple[Any, Any, Any, Any]]] = None
        self.store = store
        self.resolve_component = resolve_component
        self.config = config
        self.worker_id = worker_id or f"worker-{uuid4().hex[:8]}"
        self.stop_timeout = stop_timeout
        self.auto_provision = auto_provision
        # Effective per-session order: a custom store without serializes_sessions claims
        # marked tickets concurrently, and /config reports the gate as off.
        self.queue_per_session = config.queue_per_session and store_serializes_sessions(store)
        if config.queue_per_session and not self.queue_per_session:
            log_warning(
                f"Queue store {type(getattr(store, '_store', store)).__name__} does not set serializes_sessions; "
                "same-session runs will execute concurrently despite QueueConfig(queue_per_session=True)"
            )
        if stop_timeout >= config.lock_grace_seconds:
            # Hard validation, not a warning: violating this GUARANTEES the
            # drain-sweep race - a draining run's lease can expire mid-drain
            # and a peer reclaims a run that is still healthily finishing
            # here. Fail-fast at construction (resolve_queue_store
            # precedent); the practical constraint is lock_grace_seconds >
            # stop_timeout (default 30).
            raise ValueError(
                f"QueueWorker stop_timeout ({stop_timeout}s) must be strictly below "
                f"lock_grace_seconds ({config.lock_grace_seconds}s): a drain that can outlive "
                "the lease guarantees a peer reclaims a still-draining run mid-drain. "
                "Raise lock_grace_seconds or lower stop_timeout."
            )
        self._running = False
        self._task: Optional[asyncio.Task] = None
        # Local wake signal: set by wake() after this replica accepts work,
        # awaited by the poll loop in place of a blind sleep. Created in
        # start() so it binds to the running loop (Python 3.9 binds Events
        # to the loop current at construction).
        self._wake: Optional[asyncio.Event] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        # Set when a claim pass stopped at the concurrency cap, so the next
        # finished run wakes the loop instead of leaving the backlog to the tick
        self._saturated = False
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._heartbeat_thread: Optional[Any] = None
        self._heartbeat_stop: Optional[Any] = None
        self._in_flight: Dict[str, asyncio.Task] = {}
        self._warm_sweep_task: Optional[asyncio.Task] = None
        # Wall and monotonic time of the last heartbeat that renewed every in-flight lease.
        self._last_renewal: Optional[Tuple[float, float]] = None
        self._lease_check: Optional[asyncio.Task] = None

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        await self._prepare_store()
        self._wake = asyncio.Event()
        self._loop = asyncio.get_running_loop()
        # Lease renewal runs on a DEDICATED THREAD wherever the store allows
        # it: a liveness signal must not depend on the health of the thing
        # whose liveness it certifies. The old loop-task heartbeat died
        # exactly when it mattered - a run doing sync blocking work (sync
        # tool, sync model client, CPU-bound parse) starved the loop past
        # lock_grace and a peer swept a healthy worker; sync I/O releases
        # the GIL, so a thread keeps beating precisely when the loop cannot.
        if isinstance(self.store, _SyncStoreAdapter):
            self._start_heartbeat_thread(self.store._store.heartbeat_jobs)
        else:
            # Async persistent stores (e.g. AsyncPostgresDb) face the same
            # starvation hazard, but their engines/connections are
            # loop-affine - the worker's own instance must never be touched
            # off-loop. Clone a second instance for the thread's PRIVATE
            # event loop instead.
            thread_store = self._clone_store_for_heartbeat_thread()
            if thread_store is not None:
                self._start_heartbeat_thread(thread_store.heartbeat_jobs, owned_store=thread_store)
            else:
                from agno.job_queue.store import InMemoryQueueStore

                if not isinstance(self.store, InMemoryQueueStore):
                    # Unclonable async store: fall back to the loop task and
                    # say so - on this store a run blocking the loop CAN
                    # starve its own lease.
                    log_warning(
                        f"Durable queue heartbeat runs on the event loop for {type(self.store).__name__} "
                        "(no db_url to build a thread-local instance from): a run doing sync blocking "
                        "work can starve its own lease past lock_grace_seconds and be falsely swept. "
                        "Keep blocking work in threads, or use a store constructed from a db_url."
                    )
                # The in-memory store keeps the loop task silently: its
                # asyncio.Lock must only be awaited on the loop, and it is
                # the one topology where the hazard is structurally
                # impossible - single-process means any peer sweeper shares
                # the starved loop.
                self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        # The poll loop starts LAST, in every branch: it must never race the
        # prime into the store's lazy table init, and a claimed job must
        # never begin executing (and potentially block the loop) before the
        # heartbeat exists.
        self._task = asyncio.create_task(self._poll_loop())
        log_info(f"Job queue worker started: worker={self.worker_id} poll={self.config.poll_interval:g}s")

    async def _prepare_store(self) -> None:
        """Finish optional provisioning before heartbeat and poll tasks race to resolve tables."""
        ensure = getattr(self.store, "ensure_jobs_table", None)
        if self.auto_provision and callable(ensure):
            try:
                await ensure()
            except Exception as exc:
                log_warning(
                    f"Job queue storage preparation failed ({type(exc).__name__}); "
                    "provision the jobs table and verify database permissions. Jobs may be unavailable.",
                )
        else:
            # Third-party stores and externally provisioned databases keep the
            # existing read-only startup probe. An empty store is normal.
            with contextlib.suppress(Exception):
                await self.store.get_job(self.worker_id)

    def _clone_store_for_heartbeat_thread(self) -> Optional[Any]:
        """A second instance of an async persistent store, owned by the
        heartbeat thread's private event loop. Async engines and connections
        are loop-affine, so the worker's own instance cannot be shared with
        the thread; a clone built from the same db_url can. None when the
        store cannot be cloned (no db_url - e.g. injected engine, or the
        in-memory store)."""
        db_url = getattr(self.store, "db_url", None)
        if not db_url:
            return None
        try:
            if not isinstance(db_url, str):
                from sqlalchemy.engine import URL

                if not isinstance(db_url, URL):
                    return None
            clone = type(self.store)(
                db_url=db_url,
                db_schema=getattr(self.store, "db_schema", None),
                job_table=getattr(self.store, "job_table_name", None),
            )
        except Exception as e:
            log_warning(
                f"Could not build a heartbeat-thread instance of {type(self.store).__name__}: {type(e).__name__}"
            )
            return None
        # The clone must verifiably address the SAME rows: a store type whose
        # table/schema did not round-trip through this constructor call would
        # beat a default table - silently renewing nothing, which is worse
        # than the loud loop-task fallback.
        for attr in ("db_schema", "job_table_name"):
            if getattr(clone, attr, None) != getattr(self.store, attr, None):
                log_warning(
                    f"Heartbeat-thread instance of {type(self.store).__name__} does not target the "
                    f"same {attr} as the worker's store; falling back to the loop-task heartbeat"
                )
                return None
        return clone

    def _start_heartbeat_thread(self, beat: Any, owned_store: Any = None) -> None:
        """Run lease renewal on a dedicated daemon thread.

        ``beat`` is the store's heartbeat_jobs - either sync (called
        directly) or async (driven on the thread's private event loop; see
        _clone_store_for_heartbeat_thread). ``owned_store`` is closed by the
        thread on exit when given.
        """
        import threading

        self._heartbeat_stop = threading.Event()
        stop_event = self._heartbeat_stop
        interval = self._heartbeat_interval

        def _beat() -> None:
            # Same contract as the loop-task heartbeat: beat whatever is in
            # flight, survive store errors loudly, and keep beating through
            # the drain (stop() only sets the event after the drain settles).
            # Idle ticks with nothing in flight are no-ops. The private loop
            # exists only for an owned (async-clone) store; the sync path
            # never yields a coroutine.
            loop = asyncio.new_event_loop() if owned_store is not None else None
            try:
                while not stop_event.wait(interval):
                    try:
                        job_ids = self._in_flight_snapshot()
                        if job_ids:
                            result = beat(self.worker_id, job_ids)
                            if loop is not None and inspect.iscoroutine(result):
                                result = loop.run_until_complete(result)
                            self._record_renewal(job_ids, result)
                    except Exception as e:
                        log_error(f"Job queue heartbeat error: {e}")
            finally:
                if loop is not None:
                    with contextlib.suppress(Exception):
                        engine = getattr(owned_store, "db_engine", None)
                        if engine is not None and hasattr(engine, "dispose"):
                            loop.run_until_complete(engine.dispose())
                    loop.close()

        self._heartbeat_thread = threading.Thread(target=_beat, name=f"agno-heartbeat-{self.worker_id}", daemon=True)
        self._heartbeat_thread.start()

    def _in_flight_snapshot(self) -> List[str]:
        # Called from the heartbeat thread while the loop mutates the dict:
        # list() over a dict resized mid-iteration raises RuntimeError, so
        # retry - the window is nanoseconds and the set is tiny. No lock:
        # the store's own CAS (locked_by + running) already makes a stale
        # entry a harmless no-op.
        for _ in range(3):
            try:
                return [job_id for job_id in list(self._in_flight.keys()) if not _lease_lost(job_id)]
            except RuntimeError:
                continue
        return []

    async def stop(self) -> None:
        self._running = False
        # Stop CLAIMING, but keep the heartbeat alive through the drain: a
        # draining run that stops refreshing locked_at looks abandoned to
        # peers within lock_grace, and a peer reclaim mid-drain re-executes a
        # run that is still healthily finishing here.
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, asyncio.TimeoutError):
                await asyncio.wait_for(self._task, timeout=5)
        self._task = None
        # A warm sweep keeps running through the drain and shares its stop_timeout.
        deadline = asyncio.get_running_loop().time() + self.stop_timeout

        # Drain: give in-flight runs a chance to finish. Stamp the drain
        # cause FIRST: on drain timeout the wait_for cancels the gather,
        # which propagates cancellation into the in-flight tasks themselves
        # (the straggler loop below is the backstop, not the primary vector),
        # and the foreground cancellation-persist guards consult the cause
        # while those tasks unwind. Runs that finish healthily inside the
        # window never read it.
        from agno.run.concurrency import get_worker_ownership, set_cancellation_cause

        for draining_id in list(self._in_flight.keys()):
            # A run that lost its lease is already unwinding without writes; draining it would write.
            draining = get_worker_ownership(draining_id)
            if draining is None or draining.cancellation_cause != "lease_lost":
                set_cancellation_cause(draining_id, "drain")
        if self._in_flight:
            # asyncio.wait, NOT wait_for(gather(...)): wait never cancels its
            # awaitables on timeout, which makes the straggler loop below the
            # SINGLE point of cancellation. The old shape delivered a SECOND
            # cancel (wait_for cancelled the gather, propagating into the
            # tasks; the straggler loop then cancelled them again) - and a
            # second cancel landing inside a task's except CancelledError
            # block interrupts the drain handler's own shielded
            # persist-before-requeue, losing the run-row write the drain
            # path exists to guarantee.
            await asyncio.wait(set(self._in_flight.values()), timeout=self.stop_timeout)
        # Cancel stragglers exactly once; their jobs go back through the
        # fenced retry path
        for task in list(self._in_flight.values()):
            if not task.done():
                task.cancel()
        if self._in_flight:
            await asyncio.gather(*self._in_flight.values(), return_exceptions=True)
        self._in_flight.clear()
        # Each retirement is shielded, so a cancelled sweep still removes the computer it released.
        if self._warm_sweep_task is not None:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining > 0:
                await asyncio.wait({self._warm_sweep_task}, timeout=remaining)
            self._warm_sweep_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, asyncio.TimeoutError):
                await asyncio.wait_for(self._warm_sweep_task, timeout=5)
        self._warm_sweep_task = None
        # The heartbeat exits on its own once nothing is in flight (its loop
        # condition covers the drain and the straggler window); the cancel is
        # a backstop for a loop parked mid-sleep
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, asyncio.TimeoutError):
                await asyncio.wait_for(self._heartbeat_task, timeout=5)
        self._heartbeat_task = None
        if self._lease_check is not None and not self._lease_check.done():
            self._lease_check.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._lease_check
        self._lease_check = None
        # The heartbeat THREAD is only signalled here, after the drain and
        # straggler cleanup: in-flight runs need live leases for the whole
        # stop_timeout window. join in a worker thread so a beat in a slow
        # store call cannot block the loop; the thread is a daemon, so a
        # join timeout leaks nothing past process exit.
        if self._heartbeat_thread is not None:
            self._heartbeat_stop.set()  # type: ignore[union-attr]
            await asyncio.to_thread(self._heartbeat_thread.join, 5)
            if self._heartbeat_thread.is_alive():
                log_warning("Job queue heartbeat thread did not stop within 5s (daemon; reaped at process exit)")
            self._heartbeat_thread = None
            self._heartbeat_stop = None
        log_info("Job queue worker stopped")

    async def _poll_loop(self) -> None:
        import time as _time

        last_cleanup = _time.monotonic()
        last_sweep: Optional[float] = None
        last_warm_sweep: Optional[float] = None
        while self._running:
            try:
                # In its own task: removing many computers must not hold up claims.
                if (
                    self._sandbox_agents
                    and (last_warm_sweep is None or _time.monotonic() - last_warm_sweep >= _WARM_SWEEP_SECONDS)
                    and (self._warm_sweep_task is None or self._warm_sweep_task.done())
                ):
                    self._warm_sweep_task = asyncio.create_task(self._sweep_warm_computers())
                    last_warm_sweep = _time.monotonic()
                # The sweep keeps its own cadence (at most once per poll
                # interval): a local wake exists to claim faster, and under a
                # submission burst it must not multiply sweep queries too
                if await self._renew_own_leases():
                    if last_sweep is None or _time.monotonic() - last_sweep >= self.config.poll_interval:
                        await self._sweep_exhausted()
                        last_sweep = _time.monotonic()
                    await self._claim_burst()
                # Retention: delete old terminal jobs about once an hour
                if _time.monotonic() - last_cleanup > 3600 and callable(getattr(self.store, "cleanup_jobs", None)):
                    removed = await self.store.cleanup_jobs(self.config.retention_seconds)
                    if removed:
                        log_info(f"Job queue retention: removed {removed} old terminal jobs")
                    last_cleanup = _time.monotonic()
                await self._wait_for_work()
            except asyncio.CancelledError:
                break
            except Exception as e:
                log_error(f"Job queue poll error: {e}")
                await asyncio.sleep(self.config.poll_interval)

    def wake(self) -> None:
        """Nudge the poll loop to claim NOW. Called by the accept seams after
        a ticket commits on this replica, so the accepting replica starts
        executing its own submission in milliseconds instead of waiting out
        the poll tick - the one place the durable path's latency was visible
        (interactive submissions waiting ~poll_interval/2 before their first
        event). Durability is untouched: the row is committed before anyone
        is woken, and peers still pick the job up on their own poll if this
        replica is at capacity. Wakes coalesce (a level-triggered flag): a
        burst of submissions costs one extra claim pass, not one per submit.
        Sync, idempotent, safe from any thread, a no-op before start() or
        after stop()."""
        event, loop = self._wake, self._loop
        if event is None or loop is None or not self._running:
            return
        try:
            on_loop = asyncio.get_running_loop() is loop
        except RuntimeError:
            on_loop = False
        if on_loop:
            event.set()
        else:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(event.set)

    async def _wait_for_work(self) -> None:
        """Sleep out the poll interval, or return early on a local wake. A
        wake that arrived DURING the preceding claim pass is honoured
        immediately (the flag is checked before waiting), so a submission
        landing mid-burst is never deferred a full tick."""
        event = self._wake
        if event is None:
            await asyncio.sleep(self.config.poll_interval)
            return
        if not event.is_set():
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(event.wait(), timeout=self.config.poll_interval)
        event.clear()

    @property
    def _heartbeat_interval(self) -> float:
        return max(1.0, self.config.lock_grace_seconds / 3)

    def _record_renewal(self, job_ids: List[str], renewed: Any) -> None:
        """Note a heartbeat result; a short count starts a lease check on the loop. Safe from any thread."""
        if not isinstance(renewed, int):
            return
        if renewed >= len(job_ids):
            self._last_renewal = (time.time(), time.monotonic())
            return
        loop = self._loop
        if loop is not None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(self._start_lease_check, list(job_ids))

    def _start_lease_check(self, job_ids: List[str]) -> None:
        if self._lease_check is None or self._lease_check.done():
            self._lease_check = asyncio.create_task(self._check_leases(job_ids))

    async def _check_leases(self, job_ids: List[str]) -> None:
        """Cancel the executions here whose tickets another worker has swept or reclaimed.

        A short heartbeat count is not proof, since a store error renews nothing too: each
        ticket is read back, and a ticket that cannot be read cancels nothing.
        """
        from agno.run.concurrency import get_worker_ownership

        for job_id in job_ids:
            task = self._in_flight.get(job_id)
            ownership = get_worker_ownership(job_id)
            if (
                task is None
                or task.done()
                or ownership is None
                or ownership.worker_id != self.worker_id
                or ownership.cancellation_cause == "lease_lost"
            ):
                # An execution already cancelled for a lost lease is left to finish its cleanup.
                continue
            try:
                ticket = await self.store.get_job(job_id)
            except Exception as e:
                log_warning(f"Job queue: could not read ticket {job_id} to confirm its lease: {e}")
                continue
            # Settling its own ticket also leaves it unlocked, so that is checked after the read.
            if ticket is None or ownership.ticket_settling or task.done():
                continue
            if (
                ticket.get("status") == "running"
                and ticket.get("locked_by") == self.worker_id
                and ticket.get("attempt") == ownership.attempt
            ):
                continue
            log_warning(
                f"Job queue: job {job_id} attempt {ownership.attempt} is still executing on this worker, but its "
                f"ticket is now {ticket.get('status')} (locked by {ticket.get('locked_by')}, attempt "
                f"{ticket.get('attempt')}); cancelling this execution. {self._describe_last_renewal()}"
            )
            ownership.cancellation_cause = "lease_lost"
            task.cancel()

    def _describe_last_renewal(self) -> str:
        last = self._last_renewal
        if last is None:
            return "No full lease renewal was recorded on this worker."
        wall, monotonic = time.time() - last[0], time.monotonic() - last[1]
        text = (
            f"The last full lease renewal was {wall:.0f}s ago by the wall clock and {monotonic:.0f}s ago by the "
            f"monotonic clock; renewals are due every {self._heartbeat_interval:.0f}s."
        )
        if wall - monotonic > self._heartbeat_interval:
            text += " The wall clock moved further than the monotonic clock, which points to a host or VM pause."
        return text

    async def _renew_own_leases(self) -> bool:
        """Renew this worker's leases before any lease is judged stale; False skips the tick's sweep and claims.

        After a host or VM pause the wall clock can jump past lock_grace before the heartbeat
        beats again, and the sweep or a reclaim would take runs still executing here.
        """
        job_ids = [job_id for job_id, task in self._in_flight.items() if not task.done() and not _lease_lost(job_id)]
        if not job_ids:
            return True
        last = self._last_renewal
        if last is not None and time.time() - last[0] < 2 * self._heartbeat_interval:
            return True
        try:
            renewed = await self.store.heartbeat_jobs(self.worker_id, job_ids)
        except Exception as e:
            log_warning(f"Job queue: could not renew this worker's leases ({e}); skipping this tick's sweep and claims")
            return False
        self._record_renewal(job_ids, renewed)
        return not isinstance(renewed, int) or renewed >= len(job_ids)

    def _executing_here(self, job: Dict[str, Any]) -> bool:
        """Whether this worker is still executing the swept job's attempt."""
        from agno.run.concurrency import get_worker_ownership

        task = self._in_flight.get(job["id"])
        ownership = get_worker_ownership(job["id"])
        return (
            task is not None
            and not task.done()
            and ownership is not None
            and ownership.worker_id == self.worker_id
            and ownership.attempt == job.get("attempt")
        )

    def _begin_ticket_write(self, job_id: str) -> bool:
        """Mark the execution as settling its own ticket; False once another worker owns the ticket."""
        from agno.run.concurrency import get_worker_ownership

        ownership = get_worker_ownership(job_id)
        if ownership is None:
            return True
        if ownership.cancellation_cause == "lease_lost":
            return False
        ownership.ticket_settling = True
        return True

    async def _heartbeat_loop(self) -> None:
        # FALLBACK only (see start()): sync-wrapped stores and clonable async
        # stores beat from the dedicated thread, which survives a starved
        # event loop. This loop task cannot - acceptable for the in-memory
        # store (single process = the sweeper shares the starved loop) and
        # warned about loudly for unclonable async stores.
        interval = self._heartbeat_interval
        # Runs while claiming OR draining: stop() flips _running BEFORE the
        # drain, and the old `while self._running` condition killed the
        # heartbeat at drain start - contradicting stop()'s own comment and
        # letting a peer sweep in-flight jobs as dead during a slow drain.
        # The in-flight check keeps leases fresh exactly as long as anything
        # is still executing here, and ends the loop naturally once the
        # drain (or straggler cleanup) empties it.
        while self._running or self._in_flight:
            try:
                await asyncio.sleep(interval)
                job_ids = [job_id for job_id in self._in_flight.keys() if not _lease_lost(job_id)]
                if job_ids:
                    self._record_renewal(job_ids, await self.store.heartbeat_jobs(self.worker_id, job_ids))
            except asyncio.CancelledError:
                break
            except Exception as e:
                log_error(f"Job queue heartbeat error: {e}")

    async def _claim_burst(self) -> None:
        """Claim until the concurrency cap is reached or the queue is drained."""
        while self._running:
            self._prune_in_flight()
            # None = not explicitly configured: fall back to the process
            # setting (env var or library default), same semantics as the
            # in-process limiter
            effective_max = self.config.max_concurrency
            if effective_max is None:
                from agno.run.concurrency import get_background_max_concurrency

                effective_max = get_background_max_concurrency()
            if effective_max > 0 and len(self._in_flight) >= effective_max:
                self._saturated = True
                break
            job = await self.store.claim_job(self.worker_id, self.config.lock_grace_seconds, self.config.deployment_id)
            if job is None:
                break
            running = self._in_flight.get(job["id"])
            if running is not None and not running.done():
                log_error(
                    f"Job queue: claimed job {job['id']} while it is still executing on this worker; "
                    "not starting a second execution"
                )
                continue
            task = asyncio.create_task(self._execute_claimed(job))
            job_id = job["id"]
            self._in_flight[job_id] = task

            def _discard(_task: asyncio.Task, jid: str = job_id) -> None:
                self._in_flight.pop(jid, None)
                if self._saturated:
                    self._saturated = False
                    self.wake()

            task.add_done_callback(_discard)

    def _prune_in_flight(self) -> None:
        for job_id in [jid for jid, t in self._in_flight.items() if t.done()]:
            self._in_flight.pop(job_id, None)

    async def _sweep_warm_computers(self) -> None:
        """Retire the sandbox computers kept warm past their window, for every sandboxed agent served here.

        A session that never sends another turn would otherwise keep its paused computer
        forever. Each release is a per-row compare-and-set, so every replica may sweep.
        """
        from agno.sandbox import _harness

        # Resolve every coordinator first, so each one knows all the agents it sweeps for.
        coordinators: Dict[int, Tuple[Any, Any]] = {}
        for agent in self._sandbox_agents:
            try:
                coordinator = _harness.coordinator(agent)
            except Exception as e:
                log_warning(f"Job queue: warm sweep failed for agent {agent.get_id()}: {e}")
                continue
            coordinators.setdefault(id(coordinator), (agent, coordinator))
        for agent, coordinator in coordinators.values():
            try:
                removed = await coordinator.asweep_warm()
            except Exception as e:
                log_warning(f"Job queue: warm sweep failed for agent {agent.get_id()}: {e}")
                continue
            if removed:
                log_info(f"Job queue warm sweep: retired {removed} warm sandbox computer(s) for agent {agent.get_id()}")

    async def _sweep_exhausted(self) -> None:
        """Fail exhausted stale jobs visibly. Ownership FIRST: acquire the
        stale lock (CAS) before any run-row write - the old order stamped
        ERROR on the run row and only then discovered, via the swept-settle's
        staleness recheck, that a live heartbeat owned the ticket: a healthy
        run's row was already defaced by a sweeper that never owned it.
        Sequence: acquire -> fenced run-row persist -> stream terminal ->
        ownership-keyed ticket write. An interrupted sweep retries once its
        own lock goes stale (which doubles as the retry backoff for a
        failing run-row persist - a persistently failing write is retried
        every lock_grace, not every tick). Deliberately NOT
        deployment-filtered (asymmetric with the claim predicate): sweeping
        never executes the job, only records a failure that already
        happened, and any replica may do that honestly."""
        swept = await self.store.sweep_exhausted_jobs(self.config.lock_grace_seconds)
        for job in swept:
            if self._executing_here(job):
                continue
            try:
                await self._sweep_job(job)
            except Exception as e:
                # One job's failure must not drop the rest of the batch or this tick's claims.
                log_error(
                    f"Job queue: sweeping job {job['id']} raised ({e}); "
                    "it will be re-swept when the sweep lock goes stale"
                )

    async def _sweep_job(self, job: Dict[str, Any]) -> None:
        """Acquire, reconcile or fail one swept job (see _sweep_exhausted)."""
        if not await self.store.acquire_sweep(job["id"], self.worker_id, self.config.lock_grace_seconds):
            # Lost to a live heartbeat or another sweeper - and the run
            # row was never touched, which is the point of acquiring first
            return
        if job.get("job_type") == "eval_suite":
            await self._sweep_eval_suite_job(job)
            return
        # RECONCILE before defacing: a stale lease only proves heartbeats
        # stopped, not that the leg failed. It may have COMPLETED (crash
        # in the window between the row commit and the ticket settle),
        # CANCELLED, or PAUSED (a valid HITL continuation waiting for
        # approval). Blind-failing those produced three contradicting
        # planes - row COMPLETED, ticket failed, stream ERROR - and a
        # sweep-destroyed pause whose failed ticket then obstructed its
        # own recovery path.
        if await self._areconcile_swept_job(job):
            return
        # The message is the operator surface (it lands on job.error, the
        # log and a Task's result): it must answer the next question -
        # "why did my durable run not re-execute?" - not just state facts.
        # The run itself shows WORKER_LOST_REPLY, which is what a person reads.
        allowed = job.get("max_attempts", 1)
        error = (
            "Worker lost and attempt budget exhausted; the run will not be executed again automatically. "
            f"A crashed run fails visibly once the {allowed} execution(s) its ticket allows are spent"
        )
        if (job.get("payload") or {}).get("company_task_id"):
            # This is also the Task's result. A Task is retried by starting its next attempt: a requeue
            # of this ticket is failed again from its stored run, and the queue's setting does not
            # raise the executions a lost Task run gets.
            error += ". Start the Task's next attempt to retry."
        else:
            error += (
                " (QueueConfig.max_attempts, 1 by default): raise it to allow more automatic "
                "re-execution, or grant one attempt via POST /queue/jobs/{id}/requeue."
            )
        # A run that failed on its own keeps its error on the Task result. Read before the
        # write below, which turns an unsettled row ERROR and keeps any partial draft in it.
        task_error = error
        from agno.run.base import RunErrorCause

        component, run_output = await self._aread_job_run(job)
        stopped = self._stopped_run_fields(job, run_output, RunErrorCause.worker_lost)
        if stopped["error_cause"] is None and run_output is not None and run_output.content:
            if (job.get("payload") or {}).get("company_task_id") and self._company_db is not None:
                task_error = run_output.content
        outcome = await self._persist_run_error_outcome(job, error, component=component, **stopped)
        if outcome is None:
            # The run row could not be terminalized (component missing
            # after a deploy, session store fault). Failing the ticket now
            # would orphan the run row RUNNING/PENDING forever with nothing
            # left to revisit it - keep the ticket running under our sweep
            # lock; it is re-swept when that lock goes stale.
            log_error(
                f"Job queue: could not persist run-row error for swept job {job['id']}; "
                "it will be re-swept when the sweep lock goes stale"
            )
            return
        from agno.run.status_persist import RunPersistOutcome

        if outcome is RunPersistOutcome.TERMINAL_REFUSED:
            # The leg settled in the gap between the pre-read and our
            # write (the fenced primitive is the race arbiter): re-read
            # and reconcile instead of failing over a terminal row
            if await self._areconcile_swept_job(job):
                return
            log_error(
                f"Job queue: swept job {job['id']} refused the error write as terminal but "
                "could not be reconciled; it will be re-swept when the sweep lock goes stale"
            )
            return
        if outcome is RunPersistOutcome.STALE_ATTEMPT:
            # Anomalous: the row carries a NEWER attempt stamp than the
            # ticket we swept. The row and stream belong to that newer
            # writer - touch neither - but the ticket bookkeeping still
            # settles, or it would sit sweep-locked and re-sweep forever
            if await self.store.settle_swept_job(job["id"], self.worker_id, "failed", error):
                self._notify_requester(job, "failed")
            log_warning(
                f"Job queue: swept job {job['id']} is owned by a newer attempt on the run row; "
                "ticket failed without touching the row or stream"
            )
            return
        await self._terminate_stream_view(job)
        if self._company_db is not None:
            from agno.company.execution import _project_run_before_settle

            await _project_run_before_settle(self, job, "failed", task_error)
        if await self.store.settle_swept_job(job["id"], self.worker_id, "failed", error):
            self._notify_requester(job, "failed")
        log_warning(
            f"Job queue: swept job {job['id']} to failed; its lease held by {job.get('locked_by')} was last "
            f"renewed at {_epoch_text(job.get('locked_at'))} by the store clock ({error})"
        )

    @staticmethod
    def _requested_from(job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The conversation that asked for a ticket's work, read from the ticket alone, or None."""
        from agno.db.schemas.scheduler import REQUESTED_FROM_METADATA_KEY

        payload = job.get("payload") or {}
        asked = payload.get("company_requested_from")
        if asked is None:
            metadata = (payload.get("kwargs") or {}).get("metadata")
            asked = metadata.get(REQUESTED_FROM_METADATA_KEY) if isinstance(metadata, dict) else None
        return asked if isinstance(asked, dict) else None

    def _notify_requester(self, job: Dict[str, Any], status: Optional[str] = None) -> None:
        """Tell the conversation that asked for a ticket's work that the ticket reached a final state.

        Called after the ticket is written, beside the places that save a Task's result. status is the
        ticket status just written; without it the ticket is read, and nothing is told while it is
        still queued or running. A ticket that names no conversation is not read. It returns at once
        and raises nothing: the notice runs as a task of its own, so it cannot fail, delay or repeat
        the work.
        """
        try:
            asked = self._requested_from(job)
            if asked is None:
                return
            from agno.run.authorization import AUTHORIZATION_KEY
            from agno.run.background import _requester_listeners, _requester_notices, notify_requester

            if not _requester_listeners:
                return
            payload = job.get("payload") or {}
            task_id = payload.get("company_task_id")
            work = {"kind": "task" if task_id else "run", "id": task_id or job["id"], "run_id": job["id"]}
            if payload.get("continue"):
                # The run was paused and has been continued: a pause now is a new one.
                work["continued"] = True
            # The authority saved when the work was started, not that of a later continue.
            authority = payload.get(AUTHORIZATION_KEY)
            states = {"completed": "COMPLETED", "failed": "ERROR", "cancelled": "CANCELLED", "paused": "PAUSED"}

            async def read_then_tell() -> None:
                try:
                    ticket = await self.store.get_job(job["id"])
                    final = states.get(str((ticket or {}).get("status")))
                    if final is not None:
                        notify_requester(asked, {**work, "status": final}, authority)
                except Exception as exc:
                    log_error(f"Job queue: could not tell a conversation that job {job['id']} ended: {exc}")

            if status is not None:
                notify_requester(asked, {**work, "status": states[status]}, authority)
                return
            task = asyncio.ensure_future(read_then_tell())
            _requester_notices.add(task)
            task.add_done_callback(_requester_notices.discard)
        except Exception as exc:
            log_error(f"Job queue: could not tell a conversation that job {job.get('id')} ended: {exc}")

    async def _sweep_eval_suite_job(self, job: Dict[str, Any]) -> None:
        """Reconcile or fail one swept eval suite ticket, as _sweep_job does a run
        ticket. It has no run row: its eval run row is read and written
        instead."""
        from agno.os.routers.evals.utils import (
            afail_queued_eval_suite,
            afail_queued_eval_suite_outcome,
            ais_deleted_queued_eval_suite,
        )
        from agno.run.cancel import ais_cancelled
        from agno.run.status_persist import RunPersistOutcome

        dbs, _, _, _ = self._eval_suite_handles()
        if await self._areconcile_swept_eval_suite_job(job):
            return
        if job.get("attempt", 1) > 1:
            # Attempt 1 ensured the row, so a row missing on a later attempt
            # was deleted: it settles cancelled, never recreated as ERROR
            deleted = await ais_deleted_queued_eval_suite(dbs, job)
            if deleted is None:
                log_error(
                    f"Job queue: swept job {job['id']} could not read its eval run row; "
                    "it will be re-swept when the sweep lock goes stale"
                )
                return
            if deleted:
                await self.store.settle_swept_job(job["id"], self.worker_id, "cancelled")
                log_warning(
                    f"Job queue: swept job {job['id']} to cancelled; its lease held by {job.get('locked_by')} was "
                    f"last renewed at {_epoch_text(job.get('locked_at'))} by the store clock (deleted)"
                )
                return
        if await ais_cancelled(job["id"]):
            # Cancelled while its worker was lost: a row that still exists is
            # marked first, so no cancelled ticket sits over a RUNNING row; a
            # deleted run is not recreated as ERROR
            if not await afail_queued_eval_suite(dbs, job, "cancelled", missing_ok=True, status="CANCELLED"):
                log_error(
                    f"Job queue: could not persist run-row error for swept job {job['id']}; "
                    "it will be re-swept when the sweep lock goes stale"
                )
                return
            await self.store.settle_swept_job(job["id"], self.worker_id, "cancelled")
            log_warning(
                f"Job queue: swept job {job['id']} to cancelled; its lease held by {job.get('locked_by')} was last "
                f"renewed at {_epoch_text(job.get('locked_at'))} by the store clock (cancelled)"
            )
            return
        error = (
            "Worker lost and attempt budget exhausted; run was not re-executed. "
            "Crashed runs fail visibly instead of silently re-executing (at-most-once, "
            "max_attempts=1 by default): set QueueConfig(max_attempts=2) or higher to allow "
            "automatic re-execution, or grant one attempt via POST /queue/jobs/{id}/requeue."
        )
        outcome = await afail_queued_eval_suite_outcome(dbs, job, error, create_missing=True)
        if outcome is None:
            log_error(
                f"Job queue: could not persist run-row error for swept job {job['id']}; "
                "it will be re-swept when the sweep lock goes stale"
            )
            return
        if outcome is RunPersistOutcome.TERMINAL_REFUSED:
            # The suite finished in the gap between the pre-read and our
            # write: re-read and reconcile instead of failing over a
            # finished row
            if await self._areconcile_swept_eval_suite_job(job):
                return
            log_error(
                f"Job queue: swept job {job['id']} refused the error write as terminal but "
                "could not be reconciled; it will be re-swept when the sweep lock goes stale"
            )
            return
        if outcome is RunPersistOutcome.STALE_ATTEMPT:
            # Anomalous: the row carries a NEWER attempt stamp than the
            # ticket we swept. The row belongs to that newer writer - leave
            # it - but the ticket bookkeeping still settles
            await self.store.settle_swept_job(job["id"], self.worker_id, "failed", error)
            log_warning(
                f"Job queue: swept job {job['id']} is owned by a newer attempt on the eval run row; "
                "ticket failed without touching the row"
            )
            return
        await self.store.settle_swept_job(job["id"], self.worker_id, "failed", error)
        log_warning(
            f"Job queue: swept job {job['id']} to failed; its lease held by {job.get('locked_by')} was last "
            f"renewed at {_epoch_text(job.get('locked_at'))} by the store clock ({error})"
        )

    async def _areconcile_swept_eval_suite_job(self, job: Dict[str, Any]) -> bool:
        """Settle a swept eval suite ticket to MATCH an already-finished eval run
        row, as _areconcile_swept_job settles a run ticket. Returns False when
        the row is RUNNING, ERROR, missing or unreadable: the caller runs the
        honest failure path."""
        from agno.os.routers.evals.utils import aread_queued_eval_suite_status

        dbs, _, _, _ = self._eval_suite_handles()
        row_status = await aread_queued_eval_suite_status(dbs, job)
        if row_status not in ("PASS", "FAIL", "CANCELLED"):
            return False
        ticket_status = "cancelled" if row_status == "CANCELLED" else "completed"
        settled = await self.store.settle_swept_job(job["id"], self.worker_id, ticket_status)
        if settled:
            log_warning(
                f"Job queue: reconciled swept job {job['id']} to completed - the leg had "
                "settled before the sweep (only the ticket write was lost)"
            )
        return settled

    async def _aresolve_job_component(self, job: Dict[str, Any]) -> Optional["QueueableComponent"]:
        """The component for run-row reads and writes: an unbuildable factory
        component resolves to its row handle, so the row stays reachable."""
        resolved = await self._aresolve_job_target(job)
        if isinstance(resolved, UnbuildableComponent):
            return resolved.row_handle
        return resolved

    async def _aresolve_job_target(
        self, job: Dict[str, Any]
    ) -> Optional[Union["QueueableComponent", UnbuildableComponent]]:
        """Resolve the component a ticket names, honoring the resolution
        scope stamped at accept time. Tickets without a scope (registry
        components, pre-scope producers) resolve by type/id alone, so a
        two-argument resolver keeps working; resolvers may be sync or async."""
        # component_type / component_id are required ticket fields (QueuedJob)
        component_type, component_id = job["component_type"], job["component_id"]
        scope = (job.get("payload") or {}).get("scope")
        if scope:
            resolved = self.resolve_component(component_type, component_id, scope=scope)
        else:
            resolved = self.resolve_component(component_type, component_id)
        if inspect.isawaitable(resolved):
            resolved = await resolved
        return resolved

    async def _areconcile_swept_job(self, job: Dict[str, Any]) -> bool:
        """Settle a swept ticket to MATCH an already-settled run row.

        Reads the run row's status; when the leg actually finished
        (COMPLETED/CANCELLED) the ticket settles to the same status and the
        stream carries the WINNING terminal (stamped with the swept attempt's
        generation - a live zombie's own same-generation terminal still wins
        later, finished-work-wins). When the leg PAUSED, the ticket parks
        back to paused - the pause sentinel already stands on the stream, and
        the continue door then finds a paused ticket, so durable continuation
        works again. Returns False when the row is genuinely unsettled
        (RUNNING/PENDING/missing/unreadable): the caller runs the honest
        failure path."""
        from agno.run.base import RunStatus

        component: Any = await self._aresolve_job_component(
            job
        )  # runtime dispatch on component_type; the executor body predates the typed resolver
        if component is None or not callable(getattr(component, "aget_run_output", None)):
            return False
        try:
            run_output = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
        except Exception:
            return False
        raw_status = getattr(run_output, "status", None)
        status_value = str(getattr(raw_status, "value", raw_status) or "").upper()
        if status_value in ("COMPLETED", "CANCELLED"):
            ticket_status = status_value.lower()
            if (job.get("payload") or {}).get("stream"):
                terminal = RunStatus.completed if status_value == "COMPLETED" else RunStatus.cancelled
                with contextlib.suppress(Exception):
                    from agno.os.event_streams import get_event_stream

                    await asyncio.shield(
                        get_event_stream().complete_run(job["id"], terminal, generation=job.get("attempt"))
                    )
            if self._company_db is not None:
                from agno.company.execution import _project_run_before_settle

                await _project_run_before_settle(self, job, ticket_status)
            settled = await self.store.settle_swept_job(job["id"], self.worker_id, ticket_status)
            if settled:
                self._notify_requester(job, ticket_status)
                log_warning(
                    f"Job queue: reconciled swept job {job['id']} to {ticket_status} - the leg had "
                    "settled before the sweep (only the ticket write was lost)"
                )
            return settled
        if status_value == "PAUSED" and (getattr(run_output, "metadata", None) or {}).get("native_hitl"):
            # A native process was still executing, not a replayable HITL leg.
            # The normal owner-loss path fences/stops compute; never park this
            # as a ticket whose continuation would launch the prompt again.
            return False
        if status_value == "PAUSED":
            if (job.get("payload") or {}).get("stream"):
                # The leg's own paused sentinel is written by the executor's
                # finally block - which a crash can skip AFTER the row
                # already committed PAUSED. Repair the stream view so
                # attached tails observe the pause instead of idling against
                # a RUNNING status forever. Writing over an already-standing
                # sentinel is harmless: tails close on the last sentinel,
                # and a continuation's reopen invalidates it either way.
                with contextlib.suppress(Exception):
                    from agno.os.event_streams import get_event_stream

                    await asyncio.shield(
                        get_event_stream().complete_run(job["id"], RunStatus.paused, generation=job.get("attempt"))
                    )
            settled = await self.store.settle_swept_job(job["id"], self.worker_id, "paused")
            if settled:
                self._notify_requester(job, "paused")
                log_warning(
                    f"Job queue: parked swept job {job['id']} back to paused - the leg pausing IS "
                    "settlement, and a failed ticket would obstruct its continuation"
                )
                await self._acontinue_decided_task(job)
            return settled
        return False

    @staticmethod
    async def _awithdraw_steer(job: Dict[str, Any]) -> None:
        """Take back the steer a ticket's input was sent as, if it may still be held as one.

        Only a ticket that was never claimed can still be held as a steer: a claim withdraws the
        steer before it executes the run, and the record stays on the ticket afterwards.

        Raises 503 when the steer could not be taken back. A cancel that answered as done would
        leave the cancelled message for the other run to take in; the caller sends the cancel again.
        """
        from agno.db.schemas.jobs import STEERED_INTO_PAYLOAD_KEY
        from agno.run.steer import awithdraw_steers

        payload = job.get("payload") or {}
        steered_into = payload.get(STEERED_INTO_PAYLOAD_KEY)
        if not isinstance(steered_into, dict) or not steered_into.get("run_id"):
            return
        if job.get("attempt") or payload.get("continue"):
            return
        target = steered_into["run_id"]
        try:
            await awithdraw_steers(target, [job["id"]])
        except Exception as e:
            from fastapi import HTTPException

            log_error(f"Job queue: could not withdraw the steer of job {job['id']} from run {target}: {e}")
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Run {job['id']} was sent to run {target} as a steer, which could not be withdrawn. "
                    "Send the cancel again."
                ),
            )

    async def acancel_queued(self, run_id: str) -> bool:
        """Cancel a still-waiting ticket (QUEUED or PAUSED): run row FIRST,
        ticket tombstone second. Claimed/running jobs are not touched here:
        the cancellation manager reaches the executing attempt instead.

        The old order (tombstone, then row) left a PERMANENT divergence when
        the row write failed - a cancelled ticket over a PENDING/PAUSED run
        row that nothing ever revisits (the sweep only sees stale RUNNING).
        Row-first inverts the failure into documented semantics: on a failed
        row write the ticket stays queued/paused and the caller's
        cancellation intent - registered right after this call by every
        cancel route - kills the eventual execution/continuation leg at its
        first checkpoint, visibly, bounded by the intent TTL.

        A waiting run whose input was sent to a running run as a steer has the steer withdrawn
        with it. Raises 503 when the steer could not be withdrawn: before anything is written
        when that is known up front, so the run still waits and the cancel can be sent again."""
        prior = None
        with contextlib.suppress(Exception):
            prior = await self.store.get_job(run_id)
        if prior is None or prior.get("job_type", "run") != "run":
            return False
        if prior.get("status") not in ("queued", "paused"):
            if prior.get("status") == "cancelled":
                # A cancel sent again, after one that marked the ticket and then could not take
                # back a steer sent meanwhile. Nothing is left to cancel; the steer is.
                await self._awithdraw_steer(prior)
            return False
        from agno.run.base import CancellationStage

        # Its input may have been sent to a running run as a steer. A message that is cancelled must
        # not be taken in there either; one the run already took in stays part of that run.
        # Before any write: a steer that cannot be taken back leaves the run waiting, not half cancelled.
        await self._awithdraw_steer(prior)

        # The stage is the status the RUN held, which the ticket's own status
        # only approximates: a continued ticket sits queued again with its
        # continuation payload while the run is a paused one with history,
        # and a ticket queued for a retry backoff belongs to a run an earlier
        # attempt already executed. Only a never-claimed, never-continued
        # ticket is a run that never started.
        payload = prior.get("payload") or {}
        if prior.get("status") == "paused" or payload.get("continue"):
            reason, stage = "cancelled while paused awaiting continuation", CancellationStage.paused
        elif (prior.get("attempt") or 0) > 0:
            reason, stage = "cancelled while awaiting retry", CancellationStage.executing
        else:
            reason, stage = "cancelled before execution", CancellationStage.pending
        # Run row first (fenced): if this cannot land, do NOT tombstone - a
        # terminal ticket over a live-looking row is the one divergence
        # nothing heals. Exception: an UNRESOLVABLE component means nobody
        # (sweep included) can ever reach that row through any path -
        # refusing the tombstone would loop the ticket in sweep-retry forever
        # instead of honouring the user's cancel; keep the old loud tombstone
        # for exactly that case.
        component_reachable = await self._aresolve_job_component(prior) is not None
        if component_reachable and not await self._persist_run_error(
            prior, reason, status="cancelled", cancellation_stage=stage
        ):
            log_error(
                f"Job queue: could not persist the cancelled run row for waiting job {run_id}; "
                "ticket left as-is (the caller's cancellation intent covers any later execution)"
            )
            return False
        if not component_reachable:
            log_error(
                f"Job queue: cancelling waiting job {run_id} whose component "
                f"{prior.get('component_type')}/{prior.get('component_id')} is not resolvable; "
                "its run row (if any) cannot be terminalized by any path"
            )
        if self._company_db is not None:
            from agno.company.execution import _project_run, _project_run_before_settle

            # Save the Task result before the ticket becomes terminal; a crash
            # before this point leaves a live ticket for ordinary recovery.
            if prior.get("status") != "queued" or payload.get("continue"):
                # Only a fresh queued ticket is settled by its claim from the CANCELLED run row. A
                # paused ticket is never claimed, so it finishes and recovery rebuilds the Task.
                await _project_run_before_settle(self, prior, "cancelled", reason)
            else:
                try:
                    await _project_run(self, prior, "cancelled", reason)
                except Exception as e:
                    if not component_reachable:
                        raise
                    log_error(
                        f"Job queue: could not save the Task result for cancelled waiting job {run_id} ({e}); "
                        "ticket left as-is (its claim settles it from the CANCELLED run row)"
                    )
                    return False
        cancelled = False
        with contextlib.suppress(Exception):
            cancelled = bool(await self.store.cancel_job(run_id))
        if not cancelled:
            # Raced: a worker claimed it (queued) or a continue CAS won
            # (paused) between the row write and the tombstone. The row says
            # CANCELLED and the caller registers intent next: the racing leg
            # is cancelled at its first checkpoint and the worker's cancel
            # arm converges ticket and stream.
            log_warning(
                f"Job queue: waiting job {run_id} was claimed or continued mid-cancel; "
                "the racing leg is cancelled by the registered intent at its first checkpoint"
            )
            return False
        # The ticket could be sent as a steer until it was marked just now: after it was read above,
        # or with its steer held after the withdrawal above. The ticket as it stands says where.
        marked = None
        with contextlib.suppress(Exception):
            marked = await self.store.get_job(run_id)
        still_held: Optional[Exception] = None
        try:
            await self._awithdraw_steer(marked or prior)
        except Exception as e:
            # The run is cancelled all the same, and is reported as such below. The caller is then
            # told the steer may still be held: a cancel sent again takes it back.
            still_held = e
        from agno.os.event_streams import get_event_stream
        from agno.run.base import RunStatus

        with contextlib.suppress(Exception):
            event_stream = get_event_stream()
            # Register-then-complete: a queued non-stream run may never have
            # been registered; watchers attaching later must see CANCELLED,
            # not an unknown run
            await event_stream.register_run(run_id, RunStatus.pending)
            await asyncio.shield(event_stream.complete_run(run_id, RunStatus.cancelled))
        self._notify_requester(prior, "cancelled")
        if still_held is not None:
            raise still_held
        return True

    async def aedit_queued(self, run_id: str, input: Any) -> Optional[Dict[str, Any]]:
        """Replace the input of a run no worker has claimed: run row first, ticket second.

        Returns the updated ticket, or None when the run can no longer be
        edited: it was claimed, or sent to a run as a steer, which holds the
        input it had then. The ticket's compare-and-set decides the edit: when a claim
        wins it, the run executes its original input and its own saves put
        that input back on the row. Raises NotImplementedError for a
        sandboxed agent."""
        from agno.db.schemas.jobs import job_is_editable

        edit = getattr(self.store, "edit_job", None)
        if not callable(edit):
            return None
        prior = await self.store.get_job(run_id)
        # A Company Task's run takes its input from the Task, not from an edit.
        if prior is None or not job_is_editable(prior) or (prior.get("payload") or {}).get("company_task_id"):
            return None
        component = await self._aresolve_job_component(prior)
        if component is None:
            return None
        if getattr(component, "sandbox", None) is not None:
            # A sandboxed run's claim refuses a row whose input differs from its ticket's.
            raise NotImplementedError("Editing a queued run is not supported for sandboxed agents")
        validate_seam_input(component, input)
        await self._ashow_edited_input(component, prior, input)
        return await edit(run_id, input)

    @staticmethod
    async def _ashow_edited_input(component: Any, job: Dict[str, Any], input: Any) -> None:
        """Put an edited input on the PENDING run row, fenced so a claimed run keeps its row."""
        from agno.run.base import RunStatus
        from agno.run.status_persist import apersist_run_transition

        run = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
        if run is None or run.status != RunStatus.pending:
            return
        if hasattr(run.input, "input_content"):
            run.input.input_content = input
        else:
            run.input = input
        await apersist_run_transition(
            component,
            job["component_type"],
            job["session_id"],
            run,
            user_id=job.get("user_id"),
            extra_fields={"input": run.to_dict().get("input")},
            expected_attempt=0,
        )

    async def acancel_queued_eval_suite(self, run_id: str) -> bool:
        """Cancel a still-waiting eval suite ticket (QUEUED) whose eval run
        was cancelled or deleted, as acancel_queued cancels a run's: row first
        (CANCELLED, or already gone after a delete), ticket tombstone second.
        Claimed/running tickets are not touched here: the cancellation intent
        the cancel and delete routes register reaches the executing attempt."""
        from agno.os.routers.evals.utils import afail_queued_eval_suite

        prior = None
        with contextlib.suppress(Exception):
            prior = await self.store.get_job(run_id)
        if prior is None or prior.get("job_type") != "eval_suite" or prior.get("status") != "queued":
            return False
        dbs, _, _, _ = self._eval_suite_handles()
        if not await afail_queued_eval_suite(dbs, prior, "cancelled", missing_ok=True, status="CANCELLED"):
            log_error(
                f"Job queue: could not persist the cancelled run row for waiting job {run_id}; "
                "ticket left as-is (the caller's cancellation intent covers any later execution)"
            )
            return False
        return bool(await self.store.cancel_job(run_id))

    async def _execute_streaming(self, component: Any, job: Dict[str, Any]) -> Any:
        """Execute a queued STREAMING run: iterate the component's stream and
        publish every event to the event stream (buffer + live tails on any
        replica). Returns the final RunOutput like the non-stream path.

        On a retry attempt (attempt > 1), the previous attempt's events are
        cleaned up first - a re-execution is a fresh stream, never an append
        onto a contradicted history.
        """
        from agno.exceptions import AgentBusyError, RunCancelledException
        from agno.os.event_streams import get_event_stream
        from agno.run.base import RunStatus

        event_stream = get_event_stream()
        job_id = job["id"]
        payload = job.get("payload") or {}
        is_continuation = bool(payload.get("continue"))

        stream_generation = job.get("attempt", 1)
        with contextlib.suppress(Exception):
            # This attempt takes the stream's writer generation FIRST,
            # before any stream mutation. A zombie attempt still publishing
            # from an older claim is refused per-mutation by the backend - its
            # events cannot interleave, its sentinel cannot close this leg's
            # tails, and (if it stalled before its own leg entry) its reset
            # cannot delete this leg's events. Continuation legs pass their
            # ticket attempt too: each continue CASes the SAME ticket to a
            # new attempt, so the generation stays monotonic per run.
            await event_stream.begin_attempt(job_id, stream_generation)

        if job.get("attempt", 1) > 1 and not is_continuation:
            # Drop the contradicted attempt's events but keep the index
            # counter: reconnecting clients filter by last_event_index, and a
            # rewound index would make them skip the retry's entire output.
            # NOT for continuation legs: the prior leg's events (through the
            # pause) are VALID history the continuation appends to. Trade-off:
            # a re-driven continue leg (operator requeue after a crash) may
            # leave the crashed leg-attempt's partial events in the view - the
            # stream is the best-effort view, the run row stays authoritative.
            with contextlib.suppress(Exception):
                await event_stream.reset_run_events(job_id, generation=stream_generation)
        if is_continuation:
            # Belt-and-braces sentinel invalidation (the seam already reopened
            # on accept, fail-open): covers a seam-side Redis blip AND the
            # operator-requeue redrive of a FAILED leg - continuations never
            # reset the stream, so the failed leg's ERROR sentinel would
            # otherwise close tails attached before this leg's first event.
            # include_error is safe HERE only: this worker holds the claim.
            # An EXPIRED counter (paused run outliving the TTL across a
            # deploy) is re-seeded from the run row's stored indices - read
            # only in that case, or the continuation restarts at index 0 and
            # resuming clients dedup away every post-approval event. (The
            # seam's accept-time reopen is deliberately floorless: no event
            # is published before this reopen, so seeding here is always in
            # time.)
            with contextlib.suppress(Exception):
                floor = None
                if await event_stream.get_last_index(job_id) < 0:
                    from agno.os.utils import astream_index_floor

                    floor = await astream_index_floor(component, job_id, job["session_id"], job.get("user_id"))
                await event_stream.reopen_run(job_id, include_error=True, floor=floor)
        with contextlib.suppress(Exception):
            # Fail-open: a Redis blip here must not burn the attempt budget -
            # execution can proceed; tails degrade to the DB view
            await event_stream.register_run(job_id, RunStatus.pending)
            await event_stream.set_run_status(job_id, RunStatus.running, generation=stream_generation)

        final_output: Any = None
        is_workflow = job.get("component_type") == "workflow"
        try:
            raw_kwargs = payload.get("kwargs") or {}
            stream_events = raw_kwargs.get("stream_events", payload.get("stream_events", True))
            if is_continuation:
                # Continuation leg: same executor, only the component call
                # differs - acontinue_run re-enters the paused run under the
                # SAME run_id, so the publisher/terminal machinery below is
                # reused verbatim
                cont = payload.get("continue") or {}
                if cont.get("stream_events") is not None:
                    # The CONTINUE request's choice wins over the submit
                    # payload's: the client driving this leg said what it
                    # wants to watch
                    stream_events = cont["stream_events"]
                await self._aclear_error_cause(component, job)
                await self._arestore_paused_run_row(component, job)
                cont_kwargs = self._continuation_kwargs(job)
                cont_kwargs.update(stream=True, stream_events=stream_events)
                if not is_workflow:
                    cont_kwargs["yield_run_output"] = True
                event_iterator = component.acontinue_run(**cont_kwargs)
            else:
                extra_kwargs: Dict[str, Any] = self._payload_call_kwargs(payload)
                arun_kwargs: Dict[str, Any] = dict(
                    input=payload.get("input"),
                    session_id=job["session_id"],
                    user_id=job.get("user_id"),
                    run_id=job_id,
                    stream=True,
                    stream_events=stream_events,
                    **extra_kwargs,
                )
                if not is_workflow:
                    # Workflow streams do not support yield_run_output; the final
                    # output is loaded from the run row after the stream ends
                    arun_kwargs["yield_run_output"] = True
                if (payload.get("slack") or {}).get("followup") is True:
                    # The Slack ticket carries a flag, not a callable. Bind the tool under the restored caller.
                    from agno.os.interfaces.slack.followups import followup_context

                    arun_kwargs["run_context"] = followup_context(job_id, job["session_id"], job.get("user_id"))
                event_iterator = component.arun(**arun_kwargs)
            if inspect.iscoroutine(event_iterator):
                # Workflow acontinue_run is an async def returning the stream
                # iterator; agent/team dispatchers return it directly
                event_iterator = await event_iterator
            native_hitl = getattr(component, "_uses_native_hitl", False)
            async for event in event_iterator:
                if hasattr(event, "status") and hasattr(event, "run_id") and not hasattr(event, "event"):
                    final_output = event  # the terminal RunOutput
                    continue
                with contextlib.suppress(Exception):
                    await event_stream.add_event(job_id, event, generation=stream_generation)
                if native_hitl and getattr(event, "event", None) == "RunPaused":
                    # A harness's native permission request: the chat's stream ends at the pause, as for
                    # an Agno agent, while the native execution keeps waiting for the decision. The
                    # continuation reopens the stream before it delivers that decision.
                    with contextlib.suppress(Exception):
                        await event_stream.complete_run(job_id, RunStatus.paused, generation=stream_generation)
            if final_output is None and is_workflow:
                with contextlib.suppress(Exception):
                    final_output = await component.aget_run_output(
                        job_id, job["session_id"], user_id=job.get("user_id")
                    )
        finally:
            # The final output may come from a DB read (workflows), where status
            # round-trips as a plain str - coerce before the terminal write, or
            # complete_run dies inside this suppress and the stream never ends
            raw_status = getattr(final_output, "status", None)
            if isinstance(raw_status, str) and not isinstance(raw_status, RunStatus):
                with contextlib.suppress(ValueError):
                    raw_status = RunStatus(raw_status)
            import sys

            if isinstance(sys.exc_info()[1], RunCancelledException):
                # Cancellation propagating to the outer handler: the sentinel
                # must say CANCELLED, not a coerced ERROR
                raw_status = RunStatus.cancelled
            status = raw_status if isinstance(raw_status, RunStatus) else RunStatus.error
            # The agent was busy, so the run did not start and its ticket goes back to the
            # queue: the stream stays open for the events of the claim that does run it.
            handed_back = isinstance(sys.exc_info()[1], AgentBusyError) and hasattr(self.store, "release_job")
            # A retryable failure must NOT publish the terminal sentinel: tails
            # would close cleanly and the client would never see the retry's
            # output. Leave the stream open; the retry attempt continues it
            # (dead-producer TTL detection bounds the wait if no retry comes).
            will_retry = (
                status == RunStatus.error
                and job.get("attempt", 1) < self._failure_attempts(job)
                and not self._run_is_not_retryable(final_output)
            )
            if not will_retry and not handed_back:
                with contextlib.suppress(Exception):
                    await asyncio.shield(event_stream.complete_run(job_id, status, generation=stream_generation))
        return final_output

    async def _terminate_stream_view(self, job: Dict[str, Any], status: str = "error") -> None:
        """For STREAMING jobs failed outside their own execution (sweep, drain,
        timeout): write the terminal status into the event stream so connected
        tails end immediately - a dead producer wrote no sentinel, and without
        this, live viewers hang on keepalives until the Redis TTL expires."""
        if not (job.get("payload") or {}).get("stream"):
            return
        from agno.os.event_streams import get_event_stream
        from agno.run.base import RunStatus

        # The TRUE status: a cancelled run's SSE terminal must not claim ERROR
        # while the poll surface says CANCELLED. Stamped with the SWEPT
        # attempt's generation: if that attempt is actually alive (a false
        # death diagnosis), its own later terminal carries the same
        # generation and passes - finished-work-wins - while a reclaim at a
        # newer attempt fences this close out entirely.
        terminal = RunStatus.cancelled if status == "cancelled" else RunStatus.error
        with contextlib.suppress(Exception):
            await asyncio.shield(get_event_stream().complete_run(job["id"], terminal, generation=job.get("attempt")))

    async def _aread_job_run(self, job: Dict[str, Any]) -> Tuple[Any, Any]:
        """The job's component and its stored run, None for each one that cannot be read."""
        component: Any = None
        run_output: Any = None
        with contextlib.suppress(Exception):
            component = await self._aresolve_job_component(job)
            if component is not None:
                run_output = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
        return component, run_output

    @staticmethod
    def _stopped_run_fields(job: Dict[str, Any], run_output: Any, cause: "RunErrorCause") -> Dict[str, Any]:
        """The cause and the reply for a run AgentOS fails because its worker stopped."""
        status = getattr(run_output, "status", None)
        # A row that is already ERROR failed before its worker stopped: that is not the cause.
        if str(getattr(status, "value", status)) == "ERROR":
            return {"error_cause": None, "content": None}
        # A Task's result is rebuilt from its run's content, so a Task run keeps the operator text.
        is_task = bool((job.get("payload") or {}).get("company_task_id"))
        return {"error_cause": cause, "content": None if is_task else WORKER_LOST_REPLY}

    async def _persist_shutdown_error(self, job: Dict[str, Any]) -> bool:
        """Fail the run a shutdown interrupted with no attempt left. False when nothing could be written."""
        from agno.run.base import RunErrorCause

        component, run_output = await self._aread_job_run(job)
        stopped = self._stopped_run_fields(job, run_output, RunErrorCause.worker_shutdown)
        return await self._persist_run_error(job, "interrupted by worker shutdown", component=component, **stopped)

    async def _persist_run_error(
        self,
        job: Dict[str, Any],
        error: str,
        status: str = "error",
        cancellation_stage: Optional["CancellationStage"] = None,
        error_cause: Optional["RunErrorCause"] = None,
        content: Optional[str] = None,
        component: Any = None,
    ) -> bool:
        """Persist a terminal status on the run row so pollers see it, never a
        stuck RUNNING/PENDING. Atomic-first with attempt fencing: a later
        attempt's write owns the row; this (possibly stale) writer is fenced
        out by the stored queue_attempt. The failure reason lands on
        run.content: the polled run must carry something actionable, not just
        ERROR with content=None (the job row's error field is the operator
        surface).

        Returns True when the run row is KNOWN not to be stuck: written now,
        already terminal, fenced out by a newer attempt that owns it, or no
        row exists to orphan. Returns False (never raises) when the write
        failed or the component cannot be resolved - callers must NOT
        terminalize the queue ticket on False, or the run row is orphaned
        RUNNING/PENDING forever with nothing left to revisit it. The sweeper
        uses _persist_run_error_outcome instead: it needs the typed outcome
        (TERMINAL_REFUSED = the leg settled, reconcile rather than fail)."""
        outcome = await self._persist_run_error_outcome(
            job, error, status, cancellation_stage, error_cause, content, component
        )
        return outcome is not None

    async def _persist_run_error_outcome(
        self,
        job: Dict[str, Any],
        error: str,
        status: str = "error",
        cancellation_stage: Optional["CancellationStage"] = None,
        error_cause: Optional["RunErrorCause"] = None,
        content: Optional[str] = None,
        component: Any = None,
    ) -> Optional["RunPersistOutcome"]:
        """Typed twin of _persist_run_error (never raises): the outcome from
        the fenced persist, UPDATED when the legacy fallback persisted, or
        None when nothing could be written (component unresolvable, store
        failure) - the keep-the-ticket-alive case. error_cause is stamped on
        the run with the status; content is what a run with no content of its
        own shows instead of error; component is the job's component when the
        caller has already resolved it."""
        try:
            return await self._persist_run_error_inner(
                job, error, status, cancellation_stage, error_cause, content, component
            )
        except Exception as e:
            log_warning(f"Job queue: run-row error persist failed for job {job.get('id')}: {e}")
            return None

    async def _persist_run_error_inner(
        self,
        job: Dict[str, Any],
        error: str,
        status: str,
        cancellation_stage: Optional["CancellationStage"] = None,
        error_cause: Optional["RunErrorCause"] = None,
        content: Optional[str] = None,
        component: Any = None,
    ) -> Optional["RunPersistOutcome"]:
        if component is None:
            # runtime dispatch on component_type; the executor body predates the typed resolver
            component = await self._aresolve_job_component(job)
        if component is None:
            # A deploy removed the component: the run row (if any) is
            # unreachable, so the caller must keep the ticket alive for a
            # future sweep tick on a replica that has the component back
            log_warning(
                f"Job queue: cannot persist run-row error for job {job.get('id')} - "
                f"component not resolvable: {job.get('component_type')}/{job.get('component_id')}"
            )
            return None
        from agno.run.base import RunStatus
        from agno.run.status_persist import (
            RunPersistOutcome,
            apersist_run_status,
            component_hook,
            fallback_allowed,
            queue_terminal_writer,
        )

        terminal_writer = queue_terminal_writer(component)
        if terminal_writer is not None:
            extra = {"error_cause": error_cause.value, "content": content} if error_cause is not None else {}
            return await terminal_writer(job, error, status, cancellation_stage, **extra)
        # What the run shows when it holds no content of its own.
        shown = content or error

        fields: Dict[str, Any] = {
            "status": RunStatus.cancelled.value if status == "cancelled" else RunStatus.error.value,
        }
        if getattr(component, "_uses_native_hitl", False):
            fields["requirements"] = []
        if cancellation_stage is not None:
            # Rides the same fenced patch as the status: the adapters apply
            # fields onto the stored run, so no adapter knows the key
            fields["cancellation_stage"] = cancellation_stage.value
        if error_cause is not None:
            fields["error_cause"] = error_cause.value
        result = await apersist_run_status(
            component,
            job["component_type"],
            session_id=job["session_id"],
            run_id=job["id"],
            fields=fields,
            content_if_absent=shown,
            user_id=job.get("user_id"),
            expected_attempt=job.get("attempt"),
        )
        if not fallback_allowed(result):
            # UPDATED, STALE_ATTEMPT (a newer attempt owns the row) or
            # TERMINAL_REFUSED (completed/cancelled wins) - all final; the
            # unfenced fallback below must not run. Returned AS-IS: the
            # sweeper dispatches on the distinction (TERMINAL_REFUSED means
            # the leg settled and the sweep must reconcile, not fail)
            return result

        component_type = job["component_type"]
        persist_fallback = component_hook(component, "_apersist_run_fallback")
        if component_type == "agent" and persist_fallback is not None:
            hook_run = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
            if hook_run is not None and hook_run.status not in (RunStatus.completed, RunStatus.cancelled):
                hook_run.status = RunStatus.cancelled if status == "cancelled" else RunStatus.error
                hook_run.content = hook_run.content or shown
                if cancellation_stage is not None:
                    hook_run.cancellation_stage = cancellation_stage
                if error_cause is not None:
                    hook_run.error_cause = error_cause
                await persist_fallback(job["session_id"], hook_run, job.get("user_id"))
        elif component_type == "agent":
            from agno.agent._session import asave_run, asave_session
            from agno.agent._storage import aread_or_create_session
            from agno.run.agent import RunOutput

            session = await aread_or_create_session(component, session_id=job["session_id"], user_id=job.get("user_id"))
            run = session.get_run(job["id"])
            if isinstance(run, RunOutput) and run.status not in (RunStatus.completed, RunStatus.cancelled):
                run.status = RunStatus.cancelled if status == "cancelled" else RunStatus.error
                run.content = run.content or shown
                if cancellation_stage is not None:
                    run.cancellation_stage = cancellation_stage
                if error_cause is not None:
                    run.error_cause = error_cause
                session.upsert_run(run=run)
                # v3 substrate: the run persists via the O(1) per-run save;
                # asave_session writes only the session row
                await asave_run(component, run=run, session_id=job["session_id"], user_id=job.get("user_id"))
                await asave_session(component, session=session)
            # No row (nothing to orphan) or already terminal: not stuck
        elif component_type == "team":
            from agno.run.team import TeamRunOutput
            from agno.team._session import asave_run as team_asave_run
            from agno.team._session import asave_session as team_asave_session
            from agno.team._storage import _aread_or_create_session

            team_session = await _aread_or_create_session(
                component, session_id=job["session_id"], user_id=job.get("user_id")
            )
            team_run = team_session.get_run(job["id"])
            if isinstance(team_run, TeamRunOutput) and team_run.status not in (
                RunStatus.completed,
                RunStatus.cancelled,
            ):
                team_run.status = RunStatus.cancelled if status == "cancelled" else RunStatus.error
                team_run.content = team_run.content or shown
                if cancellation_stage is not None:
                    team_run.cancellation_stage = cancellation_stage
                if error_cause is not None:
                    team_run.error_cause = error_cause
                team_session.upsert_run(run_response=team_run)
                await team_asave_run(component, run=team_run, session_id=job["session_id"], user_id=job.get("user_id"))
                await team_asave_session(component, session=team_session)
        elif component_type == "workflow":
            # Read-only load first: _aload_or_create_session(session_state=None)
            # writes {} into session_data["session_state"], clobbering live
            # state (the exact pattern status_persist's fallback avoids)
            workflow_session = await component.aget_session(session_id=job["session_id"])
            if workflow_session is None:
                # No session row means no run row to orphan
                return RunPersistOutcome.UPDATED
            workflow_run = workflow_session.get_run(job["id"])
            if workflow_run is not None and workflow_run.status not in (RunStatus.completed, RunStatus.cancelled):
                workflow_run.status = RunStatus.cancelled if status == "cancelled" else RunStatus.error
                workflow_run.content = workflow_run.content or shown
                if cancellation_stage is not None:
                    workflow_run.cancellation_stage = cancellation_stage
                if error_cause is not None:
                    workflow_run.error_cause = error_cause
                workflow_session.upsert_run(run=workflow_run)
                # asave_* absorbs a sync DB; branching would take the sync media path, which raises on an async backend.
                await component.asave_run(run=workflow_run, session_id=job["session_id"], user_id=job.get("user_id"))
                await component.asave_session(session=workflow_session)
        return RunPersistOutcome.UPDATED

    def _retry_delay(self, attempt: int) -> int:
        """FULL-jitter exponential backoff, capped at 10x the base (the
        shutdown-drain requeue intentionally uses the flat base with no
        backoff).

        config.retry_delay_seconds is the BASE delay; attempt N waits
        uniformly in [0, min(base * 2**(N-1), base * 10)] - the AWS
        full-jitter shape. The old lower bound of `base` made attempt 1's
        range [base, base]: zero jitter, so a fleet-wide failure retried in
        lockstep at exactly base seconds - precisely the herd the jitter
        exists to break up."""
        import random

        base = self.config.retry_delay_seconds
        if base <= 0:
            return 0  # explicit no-backoff configuration (tests, dev loops)
        ceiling = min(base * (2 ** max(0, attempt - 1)), base * 10)
        return random.randint(0, ceiling)

    async def _ahonor_non_retryable_row(self, component: Any, job: Dict[str, Any]) -> bool:
        """A reclaimed job whose earlier attempt persisted an ERROR run the component marked
        non-retryable. The worker that wrote that row crashed before settling the ticket, so the
        classification lives only on the row: honor it here instead of re-executing a failure
        that would repeat. Settles the ticket failed and closes the stream view. Returns True
        when the job must not execute now: handled this way, or the row could not be read and
        execution is deferred to a later reclaim."""
        from agno.run.base import RunStatus

        reader = getattr(component, "aget_run_output", None)
        if not callable(reader) or getattr(component, "db", None) is None:
            # Nothing persisted to consult: the component keeps no run rows, so there is no
            # classification to honor and the reclaim executes as it always did.
            return False
        try:
            run = await reader(job["id"], job["session_id"], user_id=job.get("user_id"))
        except Exception as e:
            # Fail closed: without the row we cannot tell a transient failure from one the
            # component refused to retry. Do not execute; leave the claim unsettled so the
            # lease goes stale and a later reclaim reads the row again.
            log_warning(
                f"Job queue: reclaimed job {job['id']} (attempt {job['attempt']}) could not read its run row "
                f"to check retryability ({e}); deferring execution until the row can be read"
            )
            return True
        raw = getattr(run, "status", None)
        status = raw.value if isinstance(raw, RunStatus) else raw
        if (
            getattr(component, "_uses_native_hitl", False)
            and getattr(component, "sandbox", None) is None
            and run is not None
            and status not in (RunStatus.completed.value, RunStatus.cancelled.value)
            and (status in (RunStatus.running.value, RunStatus.paused.value) or (run.metadata or {}).get("native_hitl"))
        ):
            # A direct native process belonged to the lost worker. Re-entering
            # arun would repeat its tools, not reconnect to that process.
            error = "The native execution was lost with its worker; the turn cannot be replayed"
            if not await self._persist_run_error(job, error):
                return True
            await self._asettle_ticket(job["id"], job["attempt"], "failed", error)
            await self._terminate_stream_view(job, "error")
            return True
        # A run that failed by itself before its worker was lost has also spent its own budget.
        spent = job["attempt"] > self._failure_attempts(job)
        if (
            run is None
            or str(status).upper() != RunStatus.error.value
            or not (self._run_is_not_retryable(run) or spent)
        ):
            return False
        error = str(getattr(run, "content", "") or "run errored")
        log_warning(
            f"Job queue: reclaimed job {job['id']} (attempt {job['attempt']}) has a run row that failed and "
            f"is not to be retried; failing the ticket without re-executing: {error}"
        )
        await self._asettle_ticket(job["id"], job["attempt"], "failed", error)
        await self._terminate_stream_view(job, "error")
        return True

    async def _aread_earlier_attempt_run(self, component: Any, job: Dict[str, Any]) -> Any:
        """The run row an earlier attempt of this job left behind, or None when there is none to read."""
        reader = getattr(component, "aget_run_output", None)
        if not callable(reader) or getattr(component, "db", None) is None:
            return None
        try:
            return await reader(job["id"], job["session_id"], user_id=job.get("user_id"))
        except Exception as e:
            log_warning(
                f"Job queue: could not read the run row of job {job['id']} (attempt {job['attempt']}) to look for "
                f"a pause or a checkpoint ({e}); running it from its input"
            )
            return None

    async def _apark_paused_run(self, run: Any, job: Dict[str, Any]) -> bool:
        """Park a reclaimed ticket whose earlier attempt paused for a person and was lost before it
        parked the ticket itself. True when the job must not execute: executing it would run the
        whole run again from its input instead of waiting for the answer."""
        from agno.run.base import RunStatus

        raw = getattr(run, "status", None)
        if str(getattr(raw, "value", raw) or "").upper() != RunStatus.paused.value:
            return False
        if (getattr(run, "metadata", None) or {}).get("native_hitl"):
            return False
        if (job.get("payload") or {}).get("stream"):
            # The lost attempt may not have closed the stream at the pause.
            with contextlib.suppress(Exception):
                from agno.os.event_streams import get_event_stream

                await asyncio.shield(
                    get_event_stream().complete_run(job["id"], RunStatus.paused, generation=job.get("attempt"))
                )
        if await self._asettle_ticket(job["id"], job["attempt"], "paused"):
            await self._acontinue_decided_task(job)
        log_warning(
            f"Job queue: reclaimed job {job['id']} (attempt {job['attempt']}) has a run that already paused; "
            "parked the ticket as paused without executing"
        )
        return True

    async def _acontinue_decided_task(self, job: Dict[str, Any]) -> None:
        """Continue a Task run whose approvals were decided before its ticket parked."""
        if (job.get("payload") or {}).get("company_task_id"):
            from agno.company.execution import continue_decided_task_run

            await continue_decided_task_run(self, job["id"])

    def _resume_block(self, component: Any, job: Dict[str, Any], run: Any) -> Optional[Dict[str, Any]]:
        """The continue block that resumes a claimed job's run from its last checkpoint, or None
        when the run has to be executed from its input.

        Built at every claim from the run row and never written to the ticket: the row is what
        says how far the run got."""
        from agno.os.checkpoints import resumable_checkpoint_index

        payload = job.get("payload") or {}
        if (
            job.get("component_type") not in ("agent", "team")
            or getattr(component, "checkpoint", None) != "tool-batch"
            or getattr(component, "_uses_native_hitl", False)
            or payload.get("company_task_id")
        ):
            return None
        index = resumable_checkpoint_index(run)
        if index is None:
            return None
        # arun ignores these two names; a continue acts on them.
        kwargs = {
            name: value
            for name, value in self._payload_call_kwargs(payload).items()
            if name not in ("replace_original", "additional_instructions")
        }
        log_info(
            f"Job queue: job {job['id']} (attempt {job['attempt']}) resumes its run from the checkpoint "
            f"at message {index}"
        )
        return {"continue_from": index, "kwargs": kwargs}

    async def _aforget_stuck_checkpoint(self, component: Any, job: Dict[str, Any], resumed_from: Optional[int]) -> None:
        """Take the checkpoint off the run row of a resumed attempt that failed without getting past it,
        so the retry runs from the input. A resume that got further is resumed again."""
        if resumed_from is None or job["attempt"] >= self._failure_attempts(job):
            return
        run = await self._aread_earlier_attempt_run(component, job)
        index = getattr(run, "last_checkpoint_at_message_index", None)
        if run is None or not isinstance(index, int) or index > resumed_from:
            return
        from agno.run.status_persist import apersist_run_transition

        run.last_checkpoint_at_message_index = None
        try:
            await apersist_run_transition(
                component,
                job.get("component_type", ""),
                job["session_id"],
                run,
                user_id=job.get("user_id"),
                extra_fields={"last_checkpoint_at_message_index": None},
                expected_attempt=job["attempt"],
            )
            log_info(
                f"Job queue: job {job['id']} (attempt {job['attempt']}) failed where it resumed; "
                "its next attempt runs from the input"
            )
        except Exception as e:
            log_warning(f"Job queue: could not drop the checkpoint of job {job['id']} after a failed resume: {e}")

    @staticmethod
    def _failure_attempts(job: Dict[str, Any]) -> int:
        """How many executions a ticket allows a run that fails by itself: an error, an exception, a timeout.

        A ticket may allow more executions than that for a run whose worker was lost, and then names
        this lower number in its payload as max_failed_attempts. Without it one budget covers both.
        """
        allowed = job.get("max_attempts", 1)
        own = (job.get("payload") or {}).get("max_failed_attempts")
        return min(own, allowed) if isinstance(own, int) and not isinstance(own, bool) and own >= 1 else allowed

    @staticmethod
    def _run_is_not_retryable(run: Any) -> bool:
        """A run row whose component marked the failure as one that would repeat
        (``metadata["retryable"] is False``, set by external agents from their error classification)."""
        metadata = getattr(run, "metadata", None)
        return isinstance(metadata, dict) and metadata.get("retryable") is False

    @staticmethod
    def _is_permanent_failure(exc: BaseException, continuation_component: Optional[str] = None) -> bool:
        """Failures that retrying cannot cure: fail fast to the dead-letter
        surface instead of burning the attempt budget. For continuation legs,
        a non-continuable run state (RunNotContinuableError, or the
        workflow's not-paused ValueError) is equally incurable.
        ``continuation_component`` is the component_type when the job is a
        continuation leg, else None."""
        from agno.exceptions import (
            EvalError,
            InputCheckError,
            OutputCheckError,
            RunNotContinuableError,
            RunNotFoundError,
        )

        # EvalError: an eval suite the ticket cannot rebuild (no case
        # matches, an invalid judge model, a remote target)
        if isinstance(
            exc, (InputCheckError, OutputCheckError, TypeError, RunNotContinuableError, RunNotFoundError, EvalError)
        ):
            return True
        # ONLY workflows signal "cannot continue" with a bare ValueError
        # (agents/teams raise the typed RunNotContinuableError above). For
        # agent/team continuation legs a ValueError is ordinary tool/model
        # code failing - retryable within budget, never DLQ-on-sight.
        return continuation_component == "workflow" and isinstance(exc, ValueError)

    async def _aclear_error_cause(self, component: Any, job: Dict[str, Any]) -> None:
        """Drop the cause of an earlier failure from a run that is about to be continued.

        A continued run executes from its stored row, so a cause the sweep stamped on an
        earlier leg would stay on it, and a later failure of its own would read as a lost
        worker. Best-effort: a row that cannot be read or written keeps its cause."""
        try:
            run = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
            if getattr(run, "error_cause", None) is None:
                return
            from agno.run.status_persist import apersist_run_transition

            run.error_cause = None
            # The status is written as it stands: only the cause changes.
            await apersist_run_transition(
                component,
                job["component_type"],
                job["session_id"],
                run,
                user_id=job.get("user_id"),
                extra_fields={"error_cause": None},
                expected_attempt=job.get("attempt"),
            )
        except Exception as e:
            log_warning(f"Job queue: could not clear the error cause of continued run {job.get('id')}: {e}")

    async def _arestore_paused_run_row(self, component: Any, job: Dict[str, Any]) -> None:
        """Make a crashed continuation leg re-drivable (workflow only).

        A crashed/swept leg stamps the run row ERROR, and workflow
        acontinue_run hard-requires PAUSED - so without this, every operator
        requeue of a failed continuation leg raised the not-paused ValueError,
        classified permanent, and instantly failed again: the re-drive story
        was a dead letter. Before re-entering, restore ERROR -> PAUSED with a
        fenced patch (this attempt's stamped generation owns the row; the
        paused step state fields were never touched by the error stamp and
        are still there to resume from).

        ERROR only, by design: a CANCELLED run row stays terminal - cancel
        wins, and a requeued continue of a cancelled run keeps failing
        visibly. Agents/teams need no restore (their acontinue_run accepts
        ERROR-state resumes). Best-effort: if the restore cannot land,
        acontinue_run fails honestly and the ticket returns to the DLQ."""
        if job.get("component_type") != "workflow":
            return
        from agno.run.base import RunStatus

        try:
            run_output = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
            raw_status = getattr(run_output, "status", None)
            status_value = raw_status.value if isinstance(raw_status, RunStatus) else raw_status
            if status_value != RunStatus.error.value:
                return
            from agno.run.status_persist import RunPersistOutcome, apersist_run_status, fallback_allowed

            result = await apersist_run_status(
                component,
                "workflow",
                session_id=job["session_id"],
                run_id=job["id"],
                fields={"status": RunStatus.paused.value},
                user_id=job.get("user_id"),
                expected_attempt=job.get("attempt"),
            )
            if result is RunPersistOutcome.UPDATED:
                log_info(f"Job queue: restored run row {job['id']} ERROR -> PAUSED for continuation re-drive")
                return
            if not fallback_allowed(result):
                # STALE_ATTEMPT/TERMINAL_REFUSED: final - nothing to restore
                # over (and nothing was restored, so no success log)
                return
            # No atomic primitive: read-only session load + patch (same shape
            # as _persist_run_error's workflow fallback)
            workflow_session = await component.aget_session(session_id=job["session_id"])
            if workflow_session is None:
                return
            workflow_run = workflow_session.get_run(job["id"])
            if workflow_run is not None and getattr(workflow_run, "status", None) == RunStatus.error:
                workflow_run.status = RunStatus.paused
                workflow_session.upsert_run(run=workflow_run)
                # asave_* absorbs a sync DB; branching would take the sync media path, which raises on an async backend.
                await component.asave_run(run=workflow_run, session_id=job["session_id"], user_id=job.get("user_id"))
                log_info(f"Job queue: restored run row {job['id']} ERROR -> PAUSED for continuation re-drive")
        except Exception as e:
            log_warning(f"Job queue: could not restore paused run row for continuation {job.get('id')}: {e}")

    @staticmethod
    def _continuation_kwargs(job: Dict[str, Any]) -> Dict[str, Any]:
        """Rebuild acontinue_run kwargs from the ticket's merged
        payload["continue"] block, mirroring each HTTP endpoint's own parsing:
        agents wrap the stored updated_tools JSON into requirements
        (RunRequirement around ToolExecution, exactly like the inline
        endpoint), teams rebuild requirements (RunRequirement), workflows
        rebuild step_requirements (StepRequirement). The raw client JSON is
        what the seam stored, so the worker reconstructs exactly what the
        inline path would have."""
        cont = (job.get("payload") or {}).get("continue") or {}
        component_type = job.get("component_type")
        kwargs: Dict[str, Any] = dict(run_id=job["id"], session_id=job["session_id"])
        if component_type == "workflow":
            # Workflow acontinue_run takes no user_id; it loads the run by
            # (run_id, session_id) and validates the paused state itself
            reqs = cont.get("step_requirements")
            if reqs:
                from agno.workflow.types import StepRequirement

                kwargs["step_requirements"] = [StepRequirement.from_dict(r) for r in reqs]
            return kwargs
        kwargs["user_id"] = job.get("user_id")
        if component_type == "agent":
            tools = cont.get("updated_tools")
            if tools:
                from agno.models.response import ToolExecution
                from agno.run.requirement import RunRequirement

                # v3's acontinue_run consumes only `requirements`; a bare
                # updated_tools kwarg falls into **kwargs and the continue
                # dead-letters as unresolved-HITL. Same conversion as the
                # inline endpoint (agents/router.py).
                kwargs["requirements"] = [RunRequirement(tool_execution=ToolExecution.from_dict(t)) for t in tools]
        else:  # team
            reqs = cont.get("requirements")
            if reqs:
                from agno.run.requirement import RunRequirement

                kwargs["requirements"] = [RunRequirement.from_dict(r) for r in reqs]
        if cont.get("input") is not None:
            kwargs["input"] = cont["input"]
        if cont.get("continue_from") is not None:
            kwargs["continue_from"] = cont["continue_from"]
        # Extra request kwargs (dependencies, metadata, undeclared form
        # fields) ride along like the submit path's _payload_call_kwargs,
        # with every reserved/typed name stripped
        extra = dict(cont.get("kwargs") or {})
        for reserved in (
            "input",
            "session_id",
            "user_id",
            "run_id",
            "stream",
            "stream_events",
            "yield_run_output",
            "updated_tools",
            "requirements",
            "step_requirements",
            "continue_from",
            "fork",
            "regenerate",
            "background",
        ):
            extra.pop(reserved, None)
        kwargs.update(extra)
        return kwargs

    @staticmethod
    def _payload_call_kwargs(payload: Dict[str, Any]) -> Dict[str, Any]:
        """Extra kwargs for the component call, with every reserved name
        stripped. ONE definition for both executors: get_request_kwargs sweeps
        undeclared form fields into the payload, and a field named run_id
        splatted alongside the explicit keyword is a TypeError - which the
        permanent-failure classifier then terminals without retry."""
        extra = dict(payload.get("kwargs") or {})
        for reserved in ("input", "session_id", "user_id", "run_id", "stream", "stream_events", "yield_run_output"):
            extra.pop(reserved, None)
        return extra

    async def _ahonor_terminal_row(self, component: Any, job: Dict[str, Any]) -> None:
        """A claimed FRESH job whose run row is already terminal: never
        execute (see the RUNNING-stamp refusal in _execute_claimed for the
        crash window that produces this state). Settle the ticket to match
        the row and close the stream view with the same status.

        The row read resolves WHICH terminal status wins the ticket. If the
        row cannot be read (or reads back non-terminal - a race), NOTHING is
        settled: manufacturing a terminal status here could stamp a
        cancelled ticket over a COMPLETED row (multi-attempt reclaim of a
        run whose first attempt committed but crashed before settling).
        Leaving the claim to go stale hands the job to the reconciling
        sweep, which pre-reads the row and settles ticket and stream from
        the truth.
        """
        from agno.run.base import RunStatus

        job_id = job["id"]
        row_status: Optional[str] = None
        with contextlib.suppress(Exception):
            run_output = await component.aget_run_output(job_id, job["session_id"], user_id=job.get("user_id"))
            raw = getattr(run_output, "status", None)
            row_status = raw.value if isinstance(raw, RunStatus) else raw
        normalized = str(row_status).lower() if row_status is not None else None
        if normalized not in ("completed", "cancelled"):
            log_error(
                f"Job queue: claimed job {job_id} refused the RUNNING stamp as terminal but its run "
                f"row could not be read back ({row_status!r}); leaving the claim to go stale for the "
                "reconciling sweep instead of guessing a terminal status"
            )
            return
        ticket_status = normalized
        await self._asettle_ticket(job_id, job["attempt"], ticket_status)
        with contextlib.suppress(Exception):
            from agno.os.event_streams import get_event_stream

            await asyncio.shield(
                get_event_stream().complete_run(
                    job_id,
                    RunStatus.completed if ticket_status == "completed" else RunStatus.cancelled,
                    generation=job.get("attempt"),
                )
            )
        log_warning(
            f"Job queue: claimed job {job_id} has a terminal run row ({row_status}); "
            f"skipped execution and settled the ticket {ticket_status}"
        )

    async def _ahonor_delivered_steer(self, component: Any, job: Dict[str, Any]) -> bool:
        """A claimed run whose input was sent to another run as a steer executes only when that
        run did not take the message in. True when this claim must not execute the run.

        The run it was sent to has stopped executing: this ticket waited behind it in its session,
        so what that run stores is all it took in, and it takes in nothing more while this claim
        holds the session.

        Delivered: the run row is cancelled as one that never started and the ticket is settled
        with it. The steer is left as it is: a checkpointed run that failed before its first tool
        result stores the steer and has not acknowledged it, so it takes the message in again if it
        is started over from its input, and skips the id it already holds if it is continued.
        Not delivered: the steer is withdrawn, so a later continue of that run cannot take in a
        message this ticket ran, and the run executes as any other.

        When the stored run cannot be read or the steer cannot be withdrawn, the ticket is handed
        back and claimed again shortly, without counting as an attempt: executing on a guess would
        answer the message twice.
        """
        from agno.db.schemas.jobs import STEERED_INTO_PAYLOAD_KEY

        steered_into = (job.get("payload") or {}).get(STEERED_INTO_PAYLOAD_KEY)
        target = steered_into.get("run_id") if isinstance(steered_into, dict) else None
        db = getattr(component, "db", None)
        if not target or db is None:
            return False
        from agno.run.base import CancellationStage, RunStatus
        from agno.run.steer import aholds_steer, awithdraw_steers

        job_id = job["id"]
        try:
            # This run's own row was made durable above, in the session of the run it was sent to:
            # a read that shows neither run is a failed read, not a run that took nothing in.
            delivered = await aholds_steer(db, target, job["session_id"], job_id, stored_run_id=job_id)
            if not delivered:
                # A withdrawal that raises when the steer may still be held, where acknowledging would not.
                await awithdraw_steers(target, [job_id])
        except Exception as e:
            log_warning(
                f"Job queue: could not tell whether run {target} took in the steer of job {job_id}, or "
                f"withdraw it ({e}); handing the ticket back to decide on its next claim"
            )
            if not await self._arelease_ticket(component, job):
                log_error(
                    f"Job queue: could not hand back job {job_id}; leaving the claim to go stale "
                    "so a later attempt decides whether it executes"
                )
            return True
        if not delivered:
            return False
        reason = f"Delivered to run {target} as a steer"
        if not await self._persist_run_error(
            job, reason, status="cancelled", cancellation_stage=CancellationStage.pending, component=component
        ):
            log_error(
                f"Job queue: could not persist the cancelled run row for job {job_id}, whose input run {target} "
                "took in as a steer; leaving the claim to go stale so a later attempt settles it"
            )
            return True
        await self._asettle_ticket(job_id, job["attempt"], "cancelled", reason)
        with contextlib.suppress(Exception):
            from agno.os.event_streams import get_event_stream

            event_stream = get_event_stream()
            # A queued run that does not stream was never registered; a tail attached later must see CANCELLED.
            await event_stream.register_run(job_id, RunStatus.pending)
            await asyncio.shield(event_stream.complete_run(job_id, RunStatus.cancelled))
        log_info(f"Job queue: job {job_id} did not execute; run {target} took its input in as a steer")
        return True

    async def _afail_unbuildable(self, job: Dict[str, Any], target: UnbuildableComponent) -> None:
        """Terminalize (or retry) a run whose component cannot be built, with
        the same row-first rule as an execution failure: the run row, reached
        through the row handle, is written before the ticket settles."""
        job_id, attempt = job["id"], job["attempt"]
        if target.permanent or attempt >= self._failure_attempts(job):
            if not await self._persist_run_error(job, target.reason):
                log_error(
                    f"Job queue: could not persist run-row error for unbuildable job {job_id}; "
                    "leaving it stale instead of terminalizing the ticket"
                )
                return
        if target.permanent:
            await self._asettle_ticket(job_id, attempt, "failed", f"permanent: {target.reason}")
            with contextlib.suppress(Exception):
                await self._terminate_stream_view(job)
        else:
            await self._aretry_or_fail_ticket(job_id, attempt, target.reason, self._retry_delay(attempt))

    async def _asettle_ticket(
        self, job_id: str, attempt: int, status: str, error: Optional[str] = None, shielded: bool = False
    ) -> bool:
        """complete_job with MANDATORY result handling.

        A discarded settlement result is how a ticket silently stays RUNNING
        while the worker believes it finished: the store can decline (another
        worker reclaimed our claim) or fail to settle (optimistic-concurrency
        contention, store fault), and both used to look like success. The
        backstop for a genuinely unsettled ticket is the sweep - we stop
        refreshing the lock the moment we return, so the ticket is collected
        once the lease expires - but it must be LOUD, never silent."""
        if not self._begin_ticket_write(job_id):
            return False
        try:
            if self._company_db is not None and status in {"completed", "failed", "cancelled"}:
                from agno.company.execution import _project_run, _project_run_before_settle

                job = await self.store.get_job(job_id)
                if job is not None and job.get("locked_by") == self.worker_id and job.get("attempt") == attempt:
                    # A held ticket is settled from its run row without executing: by a reclaim
                    # while attempts remain (which holds it again), then by the sweep, which
                    # releases it. Each retries the Task write, so the hold lasts at most
                    # max_attempts leases. A failed ticket with attempts left would be
                    # re-executed instead, so only that one is released.
                    if status == "failed" and attempt < job.get("max_attempts", 1):
                        await _project_run_before_settle(self, job, status, error)
                    else:
                        await _project_run(self, job, status, error)
            call = self.store.complete_job(job_id, self.worker_id, attempt, status, error)
            applied = bool(await (asyncio.shield(call) if shielded else call))
        except Exception as e:
            log_error(
                f"Job queue: settling ticket {job_id} as {status!r} raised ({e}); the ticket stays RUNNING "
                "with an unrefreshed lease and will be collected by the sweep"
            )
            return False
        if not applied:
            log_error(
                f"Job queue: could not settle ticket {job_id} as {status!r} - another worker swept or reclaimed "
                "it, or the store could not commit the write. A ticket still RUNNING under this worker is "
                "collected by the sweep once its lease expires."
            )
        return applied

    async def _aretry_or_fail_ticket(
        self, job_id: str, attempt: int, error: str, delay: int, shielded: bool = False, interrupted: bool = False
    ) -> Optional[str]:
        """retry_or_fail_job with MANDATORY result handling (see
        _asettle_ticket). None means the store declined or could not commit -
        the ticket is left RUNNING for the sweep rather than silently
        assumed requeued.

        interrupted says the worker stopped the run (a shutdown), so the run did not fail by itself
        and the ticket's whole budget applies. Otherwise a ticket that allows a failed run fewer
        executions than a lost one (see _failure_attempts) is failed once those are spent."""
        if not interrupted:
            held = None
            with contextlib.suppress(Exception):
                held = await self.store.get_job(job_id)
            if held is not None and self._failure_attempts(held) <= attempt < held.get("max_attempts", 1):
                return "failed" if await self._asettle_ticket(job_id, attempt, "failed", error, shielded) else None
        if not self._begin_ticket_write(job_id):
            return None
        try:
            if self._company_db is not None:
                from agno.company.execution import _project_run

                job = await self.store.get_job(job_id)
                if (
                    job is not None
                    and job.get("locked_by") == self.worker_id
                    and job.get("attempt") == attempt
                    and attempt >= job.get("max_attempts", 1)
                ):
                    # Match the queue's retry budget, preserving write-before-terminal
                    # ordering without putting retryable work in human attention.
                    await _project_run(self, job, "failed", error)
            call = self.store.retry_or_fail_job(job_id, self.worker_id, attempt, error, delay)
            outcome = await (asyncio.shield(call) if shielded else call)
        except Exception as e:
            log_error(
                f"Job queue: retry/fail for ticket {job_id} raised ({e}); the ticket stays RUNNING "
                "with an unrefreshed lease and will be collected by the sweep"
            )
            return None
        if outcome is None:
            log_error(
                f"Job queue: could not retry-or-fail ticket {job_id} - another worker swept or reclaimed it, "
                "or the store could not commit the write. A ticket still RUNNING under this worker is "
                "collected by the sweep once its lease expires."
            )
        return outcome

    async def _arelease_ticket(self, component: Any, job: Dict[str, Any]) -> bool:
        """Hand back a ticket whose agent was busy with another run, to be claimed again shortly.

        The run did not start, so this claim does not count against the ticket's attempts and
        the run row reads PENDING again. Work for a busy agent therefore waits in the queue,
        where a restart of this worker leaves it, and not inside a claimed job, where a
        restart would fail it. False when the ticket could not be handed back; the caller
        then treats the refusal as a failed attempt.
        """
        release = getattr(self.store, "release_job", None)
        if release is None or not self._begin_ticket_write(job["id"]):
            return False
        job_id, attempt = job["id"], job["attempt"]
        if not (job.get("payload") or {}).get("continue"):
            from agno.run.base import RunStatus
            from agno.run.status_persist import RunPersistOutcome, apersist_run_status, component_hook

            # The run row goes back to what it read before this claim, attempt stamp included:
            # the ticket's attempt is about to drop by one, and a cancel of the waiting ticket
            # is fenced on the two matching. Unfenced, because the fenced write stamps the
            # attempt it is given; the claim this worker still holds is the fence.
            try:
                outcome = await apersist_run_status(
                    component,
                    job.get("component_type", ""),
                    session_id=job["session_id"],
                    run_id=job_id,
                    fields={"status": RunStatus.pending.value, "queue_attempt": attempt - 1},
                    user_id=job.get("user_id"),
                )
                persist_fallback = component_hook(component, "_apersist_run_fallback")
                if outcome in (RunPersistOutcome.MISSING, RunPersistOutcome.UNAVAILABLE) and persist_fallback:
                    # A database without the atomic update, where the claim wrote RUNNING the same way.
                    run = await component.aget_run_output(job_id, job["session_id"], user_id=job.get("user_id"))
                    if run is not None and run.status == RunStatus.running:
                        run.status = RunStatus.pending
                        await persist_fallback(job["session_id"], run, job.get("user_id"))
            except Exception as e:
                log_warning(f"Job queue: PENDING stamp failed for handed-back job {job_id}: {e}")
        try:
            released = bool(await release(job_id, self.worker_id, attempt, _BUSY_RETRY_SECONDS))
        except Exception as e:
            log_error(f"Job queue: handing back ticket {job_id} raised ({e})")
            return False
        if not released:
            log_error(
                f"Job queue: could not hand back ticket {job_id} - another worker swept or reclaimed it, "
                "or the store could not commit the write"
            )
        return released

    async def _execute_claimed(self, job: Dict[str, Any]) -> None:
        from agno.run.concurrency import worker_managed_execution

        # Ownership spans EXACTLY the execution, exception-safe by
        # construction: the early returns below (foreign job_type, missing
        # component) and pre-slot exceptions all unwind through the context
        # manager's finally - the bare mark/unmark pair leaked on all three.
        with worker_managed_execution(
            job["id"],
            self.worker_id,
            job["attempt"],
            session_serialized=(
                (job.get("payload") or {}).get("serialize_session") is True and store_serializes_sessions(self.store)
            ),
        ) as ownership:
            from agno.os.authz.run_context import restore_authorization
            from agno.run.authorization import AUTHORIZATION_KEY, _confirmation_scope, authorization_scope
            from agno.run.schedule import SCHEDULE_ID_KEY, schedule_dispatch

            payload = job.get("payload") or {}
            authority_payload = payload.get("continue") or payload
            snapshot = authority_payload.get(
                AUTHORIZATION_KEY, {"context": {}, "service_account": True, "enforce_tools": False}
            )
            authority = restore_authorization(self.authorization_app, snapshot)
            if not (snapshot or {}).get("company_routine") and (
                payload.get("company_task_id") or (snapshot or {}).get("company_executor")
            ):
                from agno.company.execution import _ExecutorAuthorization

                authority = _ExecutorAuthorization(
                    authority, task_id=payload.get("company_task_id") or (snapshot or {}).get("company_task_id")
                )
            try:
                with (
                    schedule_dispatch(lambda: authority_payload.get(SCHEDULE_ID_KEY)),
                    _confirmation_scope((payload.get("continue") or {}).get("_agno_confirmation")),
                    authorization_scope(lambda: authority),
                ):
                    await self._execute_claimed_inner(job, ownership)
            finally:
                self._notify_requester(job)

    async def _await_with_timeout(self, execution: Any, ownership: Any, component: Any = None, job: Any = None) -> Any:
        """asyncio.wait_for with cause attribution: the cancellation cause is
        stamped BEFORE the cancel is delivered, because the foreground
        cancellation-persist guards consult it while the execution unwinds.
        Also cancels the execution task when we ourselves are cancelled
        mid-wait (drain/loop shutdown) - wait_for did that, bare wait does
        not."""
        exec_task = asyncio.ensure_future(execution)
        try:
            if getattr(component, "_uses_native_hitl", False) and job is not None:
                from agno.agents._hitl import pending_ids, read_run, wait_for_execution

                last_waiting = False
                next_read = 0.0

                async def waiting() -> bool:
                    nonlocal last_waiting, next_read
                    from time import monotonic

                    if monotonic() < next_read:
                        return last_waiting
                    next_read = monotonic() + 1
                    try:
                        run = await read_run(component, job["id"], job.get("session_id"), job.get("user_id"))
                        if run is not None:
                            last_waiting = bool(pending_ids(run))
                    except Exception as error:
                        log_warning(
                            f"Could not refresh the confirmation wait for run {job['id']}; retaining last state: {error}"
                        )
                    return last_waiting

                assert self.config.timeout_seconds is not None
                finished = await wait_for_execution(
                    exec_task, self.config.timeout_seconds, component.hitl_timeout, waiting
                )
                done = {exec_task} if finished else set()
            else:
                done, _ = await asyncio.wait({exec_task}, timeout=self.config.timeout_seconds)
        except BaseException:
            # Drain or loop shutdown cancelled US (stop() stamped the drain
            # cause before cancelling): propagate to the execution task
            exec_task.cancel()
            with contextlib.suppress(Exception, asyncio.CancelledError):
                await exec_task
            raise
        if exec_task not in done:
            if ownership is not None:
                ownership.cancellation_cause = "timeout"
            exec_task.cancel()
            with contextlib.suppress(Exception, asyncio.CancelledError):
                await exec_task
            raise asyncio.TimeoutError()
        return exec_task.result()

    def _eval_suite_handles(self) -> Tuple[Any, Any, Any, Any]:
        """Resolve the dbs, agents, teams and eval suites an eval suite ticket
        runs against."""
        if self._resolve_eval_suite_handles is None:
            return {}, None, None, None
        return self._resolve_eval_suite_handles()

    async def _aholds_lease(self, job_id: str, attempt: int) -> bool:
        """Whether this worker still holds a ticket's lease, read back as
        _check_leases does. A ticket that cannot be read counts as lost: the
        write is skipped and the claim left for the sweep."""
        if _lease_lost(job_id):
            return False
        try:
            ticket = await self.store.get_job(job_id)
        except Exception as e:
            log_warning(f"Job queue: could not read ticket {job_id} to confirm its lease: {e}")
            return False
        if ticket is None:
            return False
        return (
            ticket.get("status") == "running"
            and ticket.get("locked_by") == self.worker_id
            and ticket.get("attempt") == attempt
        )

    async def _ahonor_finished_eval_suite_row(self, job: Dict[str, Any]) -> bool:
        """Settle an eval suite ticket completed when its row already holds a
        finished result, as _ahonor_terminal_row honors a terminal run row.
        Returns False when the row is not finished."""
        from agno.os.routers.evals.utils import aread_queued_eval_suite_status

        dbs, _, _, _ = self._eval_suite_handles()
        row_status = await aread_queued_eval_suite_status(dbs, job)
        if row_status not in ("PASS", "FAIL", "CANCELLED"):
            return False
        await self._asettle_ticket(
            job["id"], job["attempt"], "cancelled" if row_status == "CANCELLED" else "completed", shielded=True
        )
        log_warning(
            f"Job queue: claimed job {job['id']} has a terminal run row ({row_status}); "
            "kept the finished result and settled the ticket completed"
        )
        return True

    async def _execute_eval_suite(self, job: Dict[str, Any], ownership: Any = None) -> None:
        """Execute an eval suite ticket. It has no run row: the evals router
        rebuilds the suite and writes its eval run row, and the ticket settles,
        retries, times out and drains as a run ticket does."""
        from agno.exceptions import RunCancelledException
        from agno.os.routers.evals.utils import EvalSuiteProgress, afail_queued_eval_suite, arun_queued_eval_suite

        job_id, attempt = job["id"], job["attempt"]
        dbs, agents, teams, eval_suites = self._eval_suite_handles()
        # A run that stops early keeps the cases that finished on its row
        progress = EvalSuiteProgress()
        slot_acquired = False
        try:
            from agno.run.concurrency import background_run_slot

            slot_cm = background_run_slot(run_id=job_id)
            await slot_cm.__aenter__()
            slot_acquired = True
            execution = arun_queued_eval_suite(
                dbs,
                agents,
                teams,
                eval_suites,
                job,
                lambda: self._aholds_lease(job_id, attempt),
                progress=progress,
                authorization_app=self.authorization_app,
            )
            if self.config.timeout_seconds:
                finished = await self._await_with_timeout(execution, ownership)
            else:
                finished = await execution
            if finished is None:
                # The row could not be ensured (logged by the runner) or the
                # lease was lost
                return
            if not finished:
                log_error(
                    f"Job queue: component not found for job {job_id} "
                    f"({job['component_type']}/{job['component_id']}); leaving the claim to go stale "
                    "so a redeployed replica or the sweep can finish it"
                )
                return
            await self._asettle_ticket(job_id, attempt, "completed")
        except asyncio.CancelledError:
            if ownership is not None and ownership.cancellation_cause == "lease_lost":
                # Another worker owns the ticket now: anything written
                # here would contradict its record
                raise
            # A drain landing after the result write keeps the result, as
            # a terminal run row is honored
            honored = False
            with contextlib.suppress(Exception, asyncio.CancelledError):
                honored = await asyncio.shield(self._ahonor_finished_eval_suite_row(job))
            if honored:
                raise
            # Shutdown drain: requeue if budget remains, else the row error
            # is persisted FIRST and gates the terminal ticket write, as for
            # a run
            will_fail = attempt >= job.get("max_attempts", 1)
            if will_fail:
                holds_lease = False
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    holds_lease = await asyncio.shield(self._aholds_lease(job_id, attempt))
                if not holds_lease:
                    raise
                persisted = False
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    persisted = await asyncio.shield(
                        afail_queued_eval_suite(dbs, job, "interrupted by worker shutdown", progress=progress)
                    )
                if not persisted:
                    log_error(
                        f"Job queue: could not persist run-row error for drained job {job_id}; "
                        "leaving it stale for the post-restart sweep"
                    )
                    raise
            await self._aretry_or_fail_ticket(
                job_id,
                attempt,
                "interrupted by worker shutdown",
                self.config.retry_delay_seconds,
                shielded=True,
            )
            raise
        except RunCancelledException:
            # Cancelled while waiting for a slot or while its cases ran
            # (the run was deleted): honour it - the ticket tombstones as
            # cancelled
            if ownership is not None:
                ownership.cancellation_cause = "user_cancel"
            # A row that still exists (the delete failed, or another cancel) is
            # marked first, so no cancelled ticket sits over a RUNNING row; a
            # deleted run is not recreated
            if not await afail_queued_eval_suite(dbs, job, "cancelled", missing_ok=True, status="CANCELLED"):
                log_error(f"Job queue: cancelled job {job_id} but its run row could not be terminalized")
                return
            await self._asettle_ticket(job_id, attempt, "cancelled")
        except asyncio.TimeoutError:
            if await self._ahonor_finished_eval_suite_row(job):
                return
            error = f"Run exceeded timeout_seconds={self.config.timeout_seconds}"
            if attempt >= job.get("max_attempts", 1):
                if not await self._aholds_lease(job_id, attempt):
                    return
                if not await afail_queued_eval_suite(dbs, job, error, progress=progress):
                    log_error(
                        f"Job queue: could not persist run-row error for timed-out job {job_id}; "
                        "leaving it stale for the sweep"
                    )
                    return
            await self._aretry_or_fail_ticket(job_id, attempt, error, self._retry_delay(attempt))
        except Exception as e:
            permanent = self._is_permanent_failure(e)
            if permanent or attempt >= job.get("max_attempts", 1):
                if not await self._aholds_lease(job_id, attempt):
                    return
                if not await afail_queued_eval_suite(dbs, job, str(e), progress=progress):
                    log_error(
                        f"Job queue: could not persist run-row error for failed job {job_id}; "
                        "leaving it stale instead of terminalizing the ticket"
                    )
                    return
            if permanent:
                await self._asettle_ticket(job_id, attempt, "failed", f"permanent: {str(e)}")
            else:
                await self._aretry_or_fail_ticket(job_id, attempt, str(e), self._retry_delay(attempt))
        finally:
            if slot_acquired:
                with contextlib.suppress(Exception):
                    await slot_cm.__aexit__(None, None, None)

    async def _execute_claimed_inner(self, job: Dict[str, Any], ownership: Any = None) -> None:
        from agno.exceptions import AgentBusyError, RunCancelledException, RunNotContinuableError, RunNotFoundError
        from agno.run.base import RunStatus

        job_id, attempt = job["id"], job["attempt"]
        job_type = job.get("job_type", "run")
        payload = job.get("payload") or {}
        # The worker runs outside the request that accepted the job, so the run route marks its payloads
        from agno.run.background import RUN_ROUTE_PAYLOAD_KEY, turn_from_run_route

        turn_from_run_route.set(payload.get(RUN_ROUTE_PAYLOAD_KEY) is True)
        component_for_stamp: Any = await self._aresolve_job_component(
            job
        )  # runtime dispatch on component_type; the executor body predates the typed resolver
        if (
            attempt > 1
            and job_type == "run"
            and component_for_stamp is not None
            and not payload.get("continue")
            and await self._ahonor_non_retryable_row(component_for_stamp, job)
        ):
            return
        if (
            job_type == "run"
            and component_for_stamp is not None
            and not payload.get("continue")
            and getattr(component_for_stamp, "db", None) is not None
        ):
            # The run row must be durable before this attempt executes: the
            # ticket commits the acceptance, but the accepting request's
            # prepare can fail or die between the two writes. Without this,
            # the run executes with no row for pollers to find and the
            # attempt stamp below has nothing to fence. Idempotent: the
            # append-if-absent inside declines when a row already landed.
            # Failure leaves the claim to go stale (same rule as an
            # unresolvable component): never execute a run whose row cannot
            # be guaranteed. Continuation legs are excluded - their PAUSED
            # row exists by definition, or acontinue_run fails honestly.
            try:
                media = (payload.get("kwargs") or {}).get("media")
                await aprepare_queued_run(
                    component_for_stamp,
                    job.get("component_type", ""),
                    run_id=job_id,
                    session_id=job["session_id"],
                    user_id=job.get("user_id"),
                    input=payload.get("input"),
                    # Only a sandboxed agent's pending row records attachments.
                    **({"media": media} if media and getattr(component_for_stamp, "sandbox", None) is not None else {}),
                )
            except Exception as e:
                log_error(
                    f"Job queue: could not ensure the run row for claimed job {job_id} ({e}); "
                    "leaving the claim to go stale so a later attempt can retry"
                )
                return
        if component_for_stamp is not None:
            # Establish this attempt's generation on the run row BEFORE
            # executing: the fence compares terminal writes against the stored
            # queue_attempt, and without an up-front stamp a zombie's write
            # passes vacuously (stored None) and stamps its own stale attempt.
            from agno.run.status_persist import apersist_run_status

            try:
                await apersist_run_status(
                    component_for_stamp,
                    job.get("component_type", ""),
                    session_id=job["session_id"],
                    run_id=job_id,
                    fields={"queue_attempt": attempt},
                    user_id=job.get("user_id"),
                    expected_attempt=attempt,
                )
            except Exception as e:
                # Best-effort by design, but never SILENT: a dead session
                # store here previously logged nothing at all
                log_warning(
                    f"Job queue: attempt stamp failed for job {job_id} (worker={self.worker_id}, "
                    f"attempt={attempt}): {e}"
                )
        if job_type == "eval_suite":
            await self._execute_eval_suite(job, ownership)
            return
        if (
            job_type == "run"
            and component_for_stamp is not None
            and not payload.get("continue")
            and await self._ahonor_delivered_steer(component_for_stamp, job)
        ):
            return
        cont = payload.get("continue") or {}
        leg_attempt = cont.get("leg_attempt")
        if (
            isinstance(leg_attempt, int)
            and attempt > leg_attempt
            and component_for_stamp is not None
            and cont.get("input") is not None
            and cont.get("continue_from", "end") == "end"
            and isinstance(cont.get("input_seen"), int)
        ):
            # A requeue of a continued leg runs that continue again. Its input is not added a second
            # time when the run the lost leg saved already holds it.
            earlier = await self._aread_earlier_attempt_run(component_for_stamp, job)
            seen = _count_user_messages(earlier, cont["input"], component_for_stamp) if earlier is not None else 0
            if seen > cont["input_seen"]:
                job = {**job, "payload": {**payload, "continue": {k: v for k, v in cont.items() if k != "input"}}}
                payload = job["payload"]
        resumed = bool((payload.get("continue") or {}).get("after_failure"))
        # The checkpoint this attempt resumes from, when the worker decided to resume.
        resumed_from: Optional[int] = None
        if attempt > 1 and job_type == "run" and component_for_stamp is not None and not payload.get("continue"):
            # Read after the attempt stamp: from here a write of the earlier attempt is refused.
            earlier_run = await self._aread_earlier_attempt_run(component_for_stamp, job)
            if await self._apark_paused_run(earlier_run, job):
                return
            resume = self._resume_block(component_for_stamp, job, earlier_run)
            if resume is not None:
                # A copy for this execution only. The authority was restored from the ticket before this.
                job = {**job, "payload": {**payload, "continue": resume}}
                payload = job["payload"]
                resumed = True
                resumed_from = resume["continue_from"]
        if job_type != "run":
            # Forward-compat: a newer producer enqueued a job type this worker
            # has no executor for. Fail it visibly rather than guessing.
            await self._asettle_ticket(job_id, attempt, "failed", f"No executor registered for job type {job_type!r}")
            return
        target = await self._aresolve_job_target(job)
        if isinstance(target, UnbuildableComponent):
            await self._afail_unbuildable(job, target)
            return
        component: Any = target  # runtime dispatch on component_type; the executor body predates the typed resolver
        if component is None:
            # Same rule as every terminal path: never terminalize the ticket
            # while the run row (prepared PENDING at accept) cannot be
            # terminalized with it - without the component there is no way to
            # reach the row, and a failed ticket would orphan it forever.
            # Leave the claim to go stale: a replica that has the component
            # back reclaims it, or the sweep retries the persist each tick.
            log_error(
                f"Job queue: component not found for job {job_id} "
                f"({job['component_type']}/{job['component_id']}); leaving the claim to go stale "
                "so a redeployed replica or the sweep can finish it"
            )
            return

        is_stream = bool(payload.get("stream"))
        slot_acquired = False
        try:
            from agno.os.authz.run_context import _check_job_credential
            from agno.run.authorization import current_authorization

            # Shared per-replica cap: worker executions acquire the SAME slot
            # the SSE/detached background paths use, so max_concurrency bounds
            # one population instead of two (worker + limiter previously each
            # counted their own, allowing up to 2x per replica). The claim
            # gate still throttles claiming; this makes the execution itself
            # share the counter.
            from agno.run.concurrency import background_run_slot

            slot_cm = background_run_slot(run_id=job_id)
            await slot_cm.__aenter__()
            slot_acquired = True
            # The credential may have expired or been revoked while waiting for capacity.
            await _check_job_credential(self.authorization_app, current_authorization(), job)
            # F3: the run is now EXECUTING - pollers must see RUNNING, not the
            # accept-time PENDING (arun's own persistence only lands at
            # cleanup). Fenced with this attempt's generation; best-effort.
            # NOT for continuation legs: their run row is PAUSED, and the
            # continue machinery reads that state - workflow acontinue_run
            # hard-requires PAUSED (a pre-dispatch RUNNING write dead-letters
            # every durable workflow continue as a permanent not-paused
            # failure), and agent/team continues dispatch on the persisted
            # status (PAUSED + tools = apply HITL results). Each leg persists
            # its own status once it actually starts executing.
            # A resume from a checkpoint, and a continue of a run whose ticket
            # failed, are stamped like a fresh execution: the row is RUNNING or
            # ERROR, never PAUSED, and a row that turned COMPLETED or CANCELLED
            # since must still be honored below.
            if component is not None and (resumed or not payload.get("continue")):
                from agno.run.base import RunStatus as _RS
                from agno.run.status_persist import RunPersistOutcome as _RPO
                from agno.run.status_persist import apersist_run_status as _aps
                from agno.run.status_persist import component_hook

                stamp_outcome = None
                try:
                    stamp_outcome = await _aps(
                        component,
                        job.get("component_type", ""),
                        session_id=job["session_id"],
                        run_id=job_id,
                        # A requeued run starts again: the cause of its earlier failure goes.
                        fields={"status": _RS.running.value, "error_cause": None},
                        user_id=job.get("user_id"),
                        expected_attempt=attempt,
                    )
                except Exception as e:
                    # Best-effort by design, but never SILENT (see the
                    # attempt stamp above)
                    log_warning(
                        f"Job queue: RUNNING stamp failed for job {job_id} (worker={self.worker_id}, "
                        f"attempt={attempt}): {e}"
                    )
                persist_fallback = component_hook(component, "_apersist_run_fallback")
                if stamp_outcome in (_RPO.MISSING, _RPO.UNAVAILABLE) and (
                    persist_fallback is not None or payload.get("company_task_id")
                ):
                    # The read fails closed: an unreadable row may be a CANCELLED one this ticket must not run.
                    hook_run = await component.aget_run_output(job_id, job["session_id"], user_id=job.get("user_id"))
                    if hook_run is not None and hook_run.status in (_RS.completed, _RS.cancelled):
                        stamp_outcome = _RPO.TERMINAL_REFUSED
                    elif hook_run is not None and persist_fallback is not None:
                        hook_run.status = _RS.running
                        hook_run.error_cause = None
                        try:
                            await persist_fallback(job["session_id"], hook_run, job.get("user_id"))
                        except Exception as e:
                            log_warning(
                                f"Job queue: RUNNING fallback failed for job {job_id} (worker={self.worker_id}, "
                                f"attempt={attempt}): {e}"
                            )
                if stamp_outcome is _RPO.TERMINAL_REFUSED:
                    # The run row is already COMPLETED/CANCELLED (the guard's
                    # exact terminal set - ERROR rows pass, so operator
                    # requeue re-drives are unaffected). The canonical
                    # producer is the cancel crash window: acancel_queued
                    # persists the CANCELLED row first, and a crash before
                    # the ticket tombstone leaves a queued ticket over the
                    # terminal row. Executing it ran a cancelled run's side
                    # effects and settled the ticket completed over a
                    # CANCELLED row - a permanent divergence nothing
                    # revisits. Honor the row instead.
                    await self._ahonor_terminal_row(component, job)
                    return
            from agno.company.routines import _RoutineAuthorization
            from agno.run.authorization import current_authorization

            if isinstance(current_authorization(), _RoutineAuthorization):
                from agno.company.execution import _TaskRunRefused, _validate_executor_tools

                try:
                    _validate_executor_tools(component)
                except ValueError as e:
                    raise _TaskRunRefused(str(e)) from e
            if payload.get("company_task_id"):
                from agno.company.execution import _check_task

                await _check_task(self, job)
            if is_stream:
                execution = self._execute_streaming(component, job)
            elif payload.get("continue"):
                # Continuation leg: re-enter the paused run under the SAME
                # run_id; stamp/slot/heartbeat/retry/terminal machinery is
                # shared with fresh executions
                await self._aclear_error_cause(component, job)
                await self._arestore_paused_run_row(component, job)
                execution = component.acontinue_run(stream=False, **self._continuation_kwargs(job))
            else:
                call_kwargs = self._payload_call_kwargs(payload)
                execution = component.arun(
                    input=payload.get("input"),
                    session_id=job["session_id"],
                    user_id=job.get("user_id"),
                    run_id=job_id,
                    stream=False,
                    **call_kwargs,
                )
            if self.config.timeout_seconds:
                result = await self._await_with_timeout(execution, ownership, component, job)
            else:
                result = await execution

            status = getattr(result, "status", None)
            if status == RunStatus.paused:
                # HITL pause: the execution leg ended awaiting a human, which
                # is neither completed nor failed - the ops surface must say so
                if await self._asettle_ticket(job_id, attempt, "paused"):
                    await self._acontinue_decided_task(job)
            elif status == RunStatus.cancelled:
                await self._asettle_ticket(job_id, attempt, "cancelled")
            elif status == RunStatus.error:
                error_content = str(getattr(result, "content", "") or "run errored")
                if self._run_is_not_retryable(result):
                    # The component already classified this failure as one that repeats
                    # (a limit, authentication, billing, a bad request): re-driving it would
                    # spend the remaining attempts on the same error.
                    log_warning(
                        f"Job queue: run {job_id} failed with a non-retryable error; "
                        f"failing the ticket without retry: {error_content}"
                    )
                    await self._asettle_ticket(job_id, attempt, "failed", error_content)
                else:
                    await self._aforget_stuck_checkpoint(component, job, resumed_from)
                    await self._aretry_or_fail_ticket(job_id, attempt, error_content, self._retry_delay(attempt))
            else:
                await self._asettle_ticket(job_id, attempt, "completed")
        except asyncio.CancelledError:
            if ownership is not None and ownership.cancellation_cause == "lease_lost":
                # Another worker owns the ticket now: anything written here would contradict its record.
                raise
            # Shutdown drain: the run was interrupted, not failed by its own
            # doing — requeue if budget remains, else fail visibly. When it
            # would land failed (budget spent), the run-row error is persisted
            # FIRST and gates the terminal ticket write (shielded: we are
            # being cancelled) - a failed ticket over a stuck RUNNING row
            # would never be revisited, while a job left stale is re-swept
            # after restart.
            will_fail = attempt >= job.get("max_attempts", 1)
            if will_fail:
                persisted = False
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    persisted = await asyncio.shield(self._persist_shutdown_error(job))
                if not persisted:
                    log_error(
                        f"Job queue: could not persist run-row error for drained job {job_id}; "
                        "leaving it stale for the post-restart sweep"
                    )
                    raise
            outcome = await self._aretry_or_fail_ticket(
                job_id,
                attempt,
                "interrupted by worker shutdown",
                self.config.retry_delay_seconds,
                shielded=True,
                interrupted=True,
            )
            if outcome == "failed":
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    await asyncio.shield(self._terminate_stream_view(job))
            raise
        except RunCancelledException:
            # Cancelled while waiting for a slot (or via the cancellation
            # manager): honour it - the ticket tombstones as cancelled
            if ownership is not None:
                ownership.cancellation_cause = "user_cancel"
            from agno.run.status_persist import queue_terminal_writer

            requires_cleanup = queue_terminal_writer(component) is not None
            if not requires_cleanup:
                await self._asettle_ticket(job_id, attempt, "cancelled")
            # Ordinary components retain immediate ticket cancellation. A
            # component with external compute must finish its cleanup first.
            from agno.run.base import CancellationStage

            # The stage is what the run was doing when cancelled. Before the
            # slot: a fresh leg never started, a continuation leg is a paused
            # run with history. After the slot the component's own handler
            # has already stamped the stage, and a CANCELLED-over-CANCELLED
            # patch passes the terminal guard, so no stage is written here
            # rather than overwriting the component's
            stage = None
            if not slot_acquired:
                if resumed:
                    stage = CancellationStage.executing
                else:
                    stage = CancellationStage.paused if payload.get("continue") else CancellationStage.pending
            if not await self._persist_run_error(
                job,
                "cancelled while queued for a slot",
                status="cancelled",
                cancellation_stage=stage,
            ):
                log_error(f"Job queue: cancelled job {job_id} but its run row could not be terminalized")
                if requires_cleanup:
                    # Compute cleanup failed or its acknowledgement is unknown.
                    # Preserve the claim for reconciliation before settlement.
                    return
            if requires_cleanup:
                await self._asettle_ticket(job_id, attempt, "cancelled")
            await self._terminate_stream_view(job, status="cancelled")
        except asyncio.TimeoutError:
            error = f"Run exceeded timeout_seconds={self.config.timeout_seconds}"
            # A timed-out attempt with retry budget left is NOT terminal: the
            # retry continues the same stream, so neither the run row nor the
            # stream view may be marked ERROR yet (tails would close before the
            # retry's real output). Budget exhausted = genuinely terminal - and
            # the run-row persist gates the terminal ticket write: on failure
            # the job is left stale for the sweep instead of orphaning the row.
            if attempt >= self._failure_attempts(job):
                if not await self._persist_run_error(job, error):
                    log_error(
                        f"Job queue: could not persist run-row error for timed-out job {job_id}; "
                        "leaving it stale for the sweep"
                    )
                    return
                await self._terminate_stream_view(job)
            await self._aretry_or_fail_ticket(job_id, attempt, error, self._retry_delay(attempt))
        except Exception as e:
            busy = isinstance(e, AgentBusyError)
            if busy and await self._arelease_ticket(component, job):
                return
            permanent = self._is_permanent_failure(e, job.get("component_type") if payload.get("continue") else None)
            if resumed_from is not None and isinstance(e, (RunNotContinuableError, RunNotFoundError)):
                # The worker chose to resume: a run it cannot continue can still be executed from its input.
                permanent = False
            if permanent or attempt >= self._failure_attempts(job):
                # Terminal outcome either way: the run-row persist gates the
                # terminal ticket write below. On failure, leave the job stale
                # - budget-exhausted jobs are re-swept; a permanent failure
                # with budget left is re-claimed and fails permanently again
                # until the persist lands or the budget exhausts into the sweep.
                if not await self._persist_run_error(job, str(e)):
                    log_error(
                        f"Job queue: could not persist run-row error for failed job {job_id}; "
                        "leaving it stale instead of terminalizing the ticket"
                    )
                    return
            if permanent:
                # Invalid input / schema violations cannot be cured by retrying.
                # No retry is coming even if budget remains, so the stream view
                # must terminate here (the streaming finally skipped its
                # sentinel expecting a retry).
                await self._asettle_ticket(job_id, attempt, "failed", f"permanent: {str(e)}")
                with contextlib.suppress(Exception):
                    await self._terminate_stream_view(job)
            else:
                await self._aforget_stuck_checkpoint(component, job, resumed_from)
                outcome = await self._aretry_or_fail_ticket(job_id, attempt, str(e), self._retry_delay(attempt))
                if busy and outcome != "queued":
                    # The stream was left open for a hand-back that did not happen.
                    with contextlib.suppress(Exception):
                        await self._terminate_stream_view(job)
        finally:
            # Ownership deregistration lives in _execute_claimed's context
            # manager, not here: this finally is unreachable from the pre-try
            # early returns, which is exactly how the marker used to leak
            if slot_acquired:
                with contextlib.suppress(Exception):
                    await slot_cm.__aexit__(None, None, None)


def wake_queue_worker(queue_worker: Any) -> None:
    """Best-effort nudge of the replica's worker after a ticket became
    claimable here (accepted submission, continuation CAS, operator requeue).
    Duck-typed and tolerant on purpose: a wake is a latency optimization and
    must never be able to fail the request that triggered it - a worker
    double without wake(), or no worker at all, is simply a no-op. The
    sibling set that calls this: the eight router enqueue seams (agents x2,
    teams x2, workflows x3, eval suites), the sandbox submission,
    acontinue_via_queue, and the requeue endpoint.
    The router seams call it only after aprepare_accepted_or_abort (the eval
    suite seam: aprepare_eval_suite_accepted_or_abort): a worker woken
    earlier can claim the ticket before the run row exists, so a failed
    prepare could no longer cancel it."""
    if queue_worker is None:
        return
    with contextlib.suppress(Exception):
        queue_worker.wake()


async def asettle_paused_ticket(queue_worker: Any, run_id: str, final_status: Any) -> None:
    """Settle a durable PAUSED ticket after an INLINE continue finished.

    The inline (background=false, default) continue paths never touch the
    job store, and paused tickets are retention-exempt: without this,
    /queue reported paused forever for completed runs and the rows
    accumulated unboundedly. Maps the run's final status onto the ticket
    (completed/cancelled/failed); a re-paused or unknown status leaves the
    ticket paused (still continuable). The store call is a CAS on
    status='paused', so a queued/claimed continuation that owns the ticket
    is never clobbered - and runs that never rode the queue simply have no
    row to settle. Best-effort: a store blip leaves the ticket paused, the
    documented pre-fix state."""
    if queue_worker is None:
        return
    from agno.run.base import RunStatus

    value = final_status.value if isinstance(final_status, RunStatus) else final_status
    ticket_status = {
        RunStatus.completed.value: "completed",
        RunStatus.cancelled.value: "cancelled",
        RunStatus.error.value: "failed",
    }.get(value)
    if ticket_status is None:
        return
    error = "run errored during an inline continue" if ticket_status == "failed" else None
    with contextlib.suppress(Exception):
        await queue_worker.store.settle_paused_job(run_id, ticket_status, error)


async def araise_if_ticket_owns_continue(
    queue_worker: Any, run_id: str, component_type: Optional[str] = None, component_id: Optional[str] = None
) -> None:
    """Inline-door admission gate: a durable ticket in paused/queued/running
    OWNS its run's continuation, and no non-queue door may execute one.

    This is what makes the cross-door double-execution race structurally
    impossible: without it, an inline continue validated against the run row
    while a durable continue validated against the ticket, and both checks
    could pass before either persisted (a HITL-approved tool running twice).
    Rejecting paused too - not just queued/running - is load-bearing: gating
    only on queued/running would leave the same TOCTOU one door over (inline
    reads paused, durable CAS lands, both execute).

    The contract this enforces: a run that rode the queue is continued
    THROUGH the queue, always (background=true). Only ticketless runs - and
    fork/regenerate, which mint a NEW run - execute inline. Terminal tickets
    (completed/failed/cancelled) allow inline: the queue is done with that
    run, matching the durable seam's swept-leg philosophy. A ticket for a
    DIFFERENT component allows inline too - the caller's own run lookup
    reports not-found honestly (cross-component case).

    Raises 409 (use the durable door / continuation in progress) or 503
    (ticket lookup failed - FAIL CLOSED: executing while unable to verify
    ownership is exactly the race this gate exists to prevent). No queue
    worker configured means no tickets can exist: allow.
    """
    if queue_worker is None:
        return
    from fastapi import HTTPException

    try:
        # STRICT lookup: the production adapters' plain get_job swallows
        # store failures into None, and None here means "no ticket - allow
        # the inline door", which reopens the cross-door double-execution
        # race during exactly the outages this gate exists for. Third-party
        # stores whose get_job lacks the strict flag keep best-effort
        # semantics (the TypeError retry below).
        try:
            job = await queue_worker.store.get_job(run_id, strict=True)
        except TypeError:
            job = await queue_worker.store.get_job(run_id)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail=f"Could not verify continuation ownership for run {run_id}; retry the request",
        )
    if job is None or job.get("job_type", "run") != "run":
        return
    if component_type is not None and job.get("component_type") != component_type:
        return
    if component_id is not None and job.get("component_id") != component_id:
        return
    status = job.get("status")
    if status == "paused":
        # The message carries its own escape hatch: when the run ROW is
        # missing while this paused ticket survives (a lost row after a
        # session-store fault), background=true itself fails not-found and
        # falls through to this gate - without the second sentence the 409
        # told the caller to do exactly what it just did, a dead end.
        raise HTTPException(
            status_code=409,
            detail=f"Run {run_id} was submitted through the durable queue; continue it with "
            "background=true (the queue owns its continuations). If background=true cannot "
            "find the run, its row is missing while the ticket survives: cancel the run and "
            "requeue the ticket from the /queue operations surface.",
        )
    if status == "running":
        # A worker holds the run, or held it and was lost. Nothing can tell the two apart until
        # its lease expires, so the caller is told when that is.
        grace = getattr(getattr(queue_worker, "config", None), "lock_grace_seconds", None)
        grace = grace if isinstance(grace, int) else 60
        locked_at = job.get("locked_at")
        left = int(locked_at + grace - time.time()) + 1 if isinstance(locked_at, (int, float)) else grace
        raise HTTPException(
            status_code=409,
            detail=f"Run {run_id} is executing on a queue worker; poll the run. If that worker was lost, "
            f"the run is retried or marked failed within {grace} seconds of its last sign of life, "
            "and can be continued then.",
            headers={"Retry-After": str(min(max(left, 1), grace))},
        )
    if status == "queued":
        raise HTTPException(
            status_code=409,
            detail=f"A continuation of run {run_id} is already queued or executing; "
            "poll the run or attach via a background=true continue",
        )


async def acontinue_via_queue(
    queue_worker: Any,
    run_id: str,
    continue_payload: Dict[str, Any],
    stream_requested: bool = False,
    component_type: Optional[str] = None,
    component_id: Optional[str] = None,
    after_failure: bool = False,
    as_submitted: bool = False,
) -> Optional[Dict[str, Any]]:
    """Durable path for a continue of a PAUSED run: CAS the existing ticket
    paused -> queued (never a new row - id == run_id is load-bearing).

    With as_submitted the leg runs with the authority and schedule the run was
    submitted with, not this caller's: for a continue nobody asked for by name,
    such as one that follows a resolved approval.

    With after_failure the run is not paused: it stopped mid-flight and its
    ticket is failed. That ticket is flipped failed -> queued instead, and
    None is returned for a paused or running ticket. See
    acontinue_after_failure, which checks the run row first.

    Preconditions checked by the CALLER: the run row is PAUSED, the component
    passed the queueability guard (plain registry instance, not remote,
    fork/regenerate false), and continue_payload is JSON-clean.

    Returns None when the durable path does not apply and the caller must
    fall back to the detached path: no ticket (the run never rode the queue,
    or retention cleaned a terminal ticket), a foreign job_type, or a
    terminal ticket under a paused run row. Otherwise returns
    {"outcome": ..., "job": row, "tail_from": index|None}:
    - queued: accepted. Cancellation intent is deliberately NOT touched
      (no automatic cleanup exists anywhere - stale intent cancels the leg
      visibly and the operator override lives on the requeue endpoint). For
      streaming submissions the stream status flips PAUSED -> PENDING via
      the atomic reopen so a fresh tail does not treat the settled pause as
      terminal (the worker stamps RUNNING at claim).
    - attach: a continue was already accepted and is queued (double-click) -
      attach to it; this click's inputs are discarded.
    - settling: the ticket is running while the run row says PAUSED - either
      the pausing leg has not parked the ticket yet, or a just-accepted
      continue's leg has not stamped the run row. Attaching would silently
      drop this click's inputs: refuse with retry (the window is the gap
      between two adjacent writes).
    - conflict: the CAS lost to a raced terminal transition (e.g. a cancel).
    - stream_mismatch: the caller wants an SSE/WS tail but the submission
      was non-streaming - its continuation never publishes events, so a tail
      would idle and close silently. Checked BEFORE the CAS: the refusal
      must not leave an accepted continuation behind it.

    ``tail_from`` (stream tickets only) is the tail floor captured BEFORE
    the ticket became claimable: read after the CAS, a fast worker's first
    continuation events would inflate the count and the tail would silently
    skip the start of the continuation output.
    """
    job = None
    with contextlib.suppress(Exception):
        job = await queue_worker.store.get_job(run_id)
    if job is None or job.get("job_type", "run") != "run":
        return None
    # Component identity: the ticket must belong to the component the caller
    # is continuing THROUGH. Without this, a paused agent run continued via
    # /teams/{id}/runs/{run_id}/continue reaches the CAS - the ticket gets a
    # team-shaped requirements block, the worker continues the agent with no
    # updated_tools, and the pending approval resolves as rejected while the
    # caller got a 202. Mismatch falls to the detached path, whose own run
    # lookup reports not-found honestly.
    if component_type is not None and job.get("component_type") != component_type:
        log_warning(
            f"Continue for run {run_id} via {component_type}/{component_id} does not match its "
            f"ticket ({job.get('component_type')}/{job.get('component_id')}); durable path declined"
        )
        return None
    if component_id is not None and job.get("component_id") != component_id:
        log_warning(
            f"Continue for run {run_id} via {component_type}/{component_id} does not match its "
            f"ticket ({job.get('component_type')}/{job.get('component_id')}); durable path declined"
        )
        return None
    ticket_streams = bool((job.get("payload") or {}).get("stream"))
    if stream_requested and not ticket_streams:
        # Pre-CAS by construction: the submit-time stream flag is immutable,
        # so this refusal can never race an acceptance
        return {"outcome": "stream_mismatch", "job": job, "tail_from": None}
    status = job.get("status")
    # Tail floor BEFORE any acceptance, from the INDEX COUNTER (get_last_index),
    # never the event count: indices are strictly increasing but not gapless
    # and survive buffer trims, so count-1 under-shoots and would replay
    # pre-approval history into the continue response. The pause is settled
    # (no producer is writing), so the counter is stable until OUR CAS makes
    # the ticket claimable.
    tail_from: Optional[int] = None
    if ticket_streams:
        with contextlib.suppress(Exception):
            from agno.os.event_streams import get_event_stream

            last_index = await get_event_stream().get_last_index(run_id)
            tail_from = last_index if last_index >= 0 else None
    if status == "running":
        if after_failure:
            # The run is executing, or its worker's lease has not expired yet: the inline gate says so.
            return None
        return {"outcome": "settling", "job": job, "tail_from": tail_from}
    if status == "queued":
        existing_continue = (job.get("payload") or {}).get("continue")
        if existing_continue:
            # Attach uses the WINNER's persisted boundary (stamped into the
            # payload by the accepted continue's CAS), not a recomputed one:
            # by attach time the leg may have started publishing, and a fresh
            # floor would skip its early events for the attacher.
            persisted = existing_continue.get("tail_from", tail_from)
            return {"outcome": "attach", "job": job, "tail_from": persisted}
        # A queued ticket without a continue block is a fresh submission that
        # has not executed - continuing it is a state error the detached
        # path reports properly (the run row cannot be PAUSED and the ticket
        # pre-execution at once except transiently)
        return None
    if status != ("failed" if after_failure else "paused"):
        # Terminal ticket under a paused run row (e.g. the leg was swept or
        # timed out after the pause write): the detached path can still
        # continue the run; the caller logs the bypass
        return None
    from agno.run.authorization import _confirmation

    continue_payload = _stamp_job_context(continue_payload)
    if as_submitted:
        from agno.run.authorization import AUTHORIZATION_KEY
        from agno.run.schedule import SCHEDULE_ID_KEY

        submitted = job.get("payload") or {}
        for key in (AUTHORIZATION_KEY, SCHEDULE_ID_KEY):
            # An absent key stays absent: the worker reads its own default for it.
            continue_payload.pop(key, None)
            if key in submitted:
                continue_payload[key] = submitted[key]
    # Only the transport can supply a verified decision. Never take it from the request.
    continue_payload.pop("_agno_confirmation", None)
    decision = None if as_submitted else _confirmation.get()
    if decision and decision["run_id"] == run_id:
        continue_payload["_agno_confirmation"] = decision
    if "stream_events" not in continue_payload:
        # Hoist the CONTINUE request's stream_events choice to where the
        # worker reads it (cont["stream_events"] wins over the submit
        # payload's). The agents/teams doors sweep undeclared form fields
        # into continue_payload["kwargs"], where _continuation_kwargs
        # strips it as reserved - without the hoist the client's choice
        # for this leg was silently dropped.
        _cont_kwargs = continue_payload.get("kwargs") or {}
        if "stream_events" in _cont_kwargs:
            continue_payload["stream_events"] = _cont_kwargs["stream_events"]
    if ticket_streams:
        # Persist the tail boundary in the continue block so every attacher
        # reads the accepted click's floor instead of recomputing one after
        # the leg already started publishing
        continue_payload["tail_from"] = tail_from
    # The seam deliberately does NOT clear cancellation intent. Every
    # automatic deletion scheme reviewed (ordering, timing grace, value
    # tokens, sidecar tokens) had a window where a delayed cleanup could
    # erase a NEWER, legitimate cancel - unsolvable while intent is
    # unscoped shared state with mixed-version writers. The contract is:
    # stale intent (a cancel recorded against an earlier leg that never
    # consumed it) cancels the continuation leg at its first checkpoint,
    # VISIBLY, and expires with its TTL; the operator remedy is
    # requeue with clear_cancellation=true - an explicit human override,
    # not silent automation. Attempt-scoped intent (roadmap, with the
    # queue/steering ownership convergence) dissolves this entirely.
    if after_failure:
        parameters = inspect.signature(queue_worker.store.continue_job).parameters.values()
        if not any(p.name == "from_failed" or p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters):
            log_warning(
                f"Job queue: {type(queue_worker.store).__name__}.continue_job cannot flip a failed ticket; "
                f"run {run_id} is continued in this process"
            )
            return None
        # The worker reads this: the leg starts from a row that is not PAUSED.
        continue_payload["after_failure"] = True
        result = await queue_worker.store.continue_job(run_id, continue_payload, from_failed=True)
    else:
        result = await queue_worker.store.continue_job(run_id, continue_payload)
    if result.get("outcome") == "queued":
        wake_queue_worker(queue_worker)
    if result.get("outcome") == "attach":
        # CAS-race loser: both callers read paused, the other one won. Its
        # boundary is the accepted one - ours may already include the
        # winner-leg's first events and would skip them for this attacher.
        persisted = ((result.get("job") or {}).get("payload") or {}).get("continue") or {}
        result["tail_from"] = persisted.get("tail_from", tail_from)
    else:
        result["tail_from"] = tail_from
    if result.get("outcome") == "queued" and ticket_streams:
        # PAUSED is tail-terminal in the event stream (status AND a stream
        # sentinel): without reopening, a tail attached between accept and
        # the leg's first event replays the settled pause and closes empty.
        # reopen_run is ATOMIC per implementation (buffer-sync in-memory,
        # WATCH/MULTI CAS + sentinel-invalidating marker on Redis) and
        # declines if a racing worker already wrote a newer status - PENDING
        # never overwrites a terminal state. Fail-open - the continue is
        # already accepted; a failed reopen only degrades the live view.
        with contextlib.suppress(Exception):
            from agno.os.event_streams import get_event_stream

            # A failed run's stream ended with an error: that end is lifted too, unless the leg's own attempt has begun.
            await get_event_stream().reopen_run(
                run_id, include_error=after_failure, generation=job.get("attempt") if after_failure else None
            )
    return result


async def acontinue_after_failure(
    queue_worker: Any,
    component: Any,
    component_type: str,
    component_id: Optional[str],
    run_id: str,
    session_id: Optional[str],
    user_id: Optional[str],
    continue_payload: Dict[str, Any],
    stream_requested: bool = False,
    replace_original: Optional[bool] = None,
    additional_instructions: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Put the continue of a run whose queue ticket failed back on that ticket.

    A run that rode the queue and stopped mid-flight (run row RUNNING or ERROR, ticket failed) is
    continued by a worker, whatever the caller asked for. Executed in the accepting process it has
    no ticket behind it, so nothing notices when that process dies, and its writes are not fenced.

    Returns the acontinue_via_queue result when the continue was accepted ("queued") or joins one
    already accepted ("attach"). Returns None when this does not apply and the caller continues as
    it did before: no failed ticket for this component, a run that is paused or finished, or a
    store that cannot flip a failed ticket.

    Raises 400 for fields the inline continue refuses, and 409 for a streaming caller on a ticket
    submitted without streaming: the leg publishes no events to tail, and executed in the accepting
    process it would be invisible to the next continue of the same run.
    """
    reader = getattr(component, "aget_run_output", None)
    if queue_worker is None or not callable(reader):
        return None
    from fastapi import HTTPException

    from agno.run.base import RunStatus
    from agno.utils.agent import continue_field_conflict

    # The ticket first: most continues are of runs with no failed ticket, and need no row read here.
    current: Optional[Dict[str, Any]] = None
    with contextlib.suppress(Exception):
        current = await queue_worker.store.get_job(run_id)
    if current is None or current.get("status") not in ("failed", "queued"):
        return None
    if (current.get("payload") or {}).get("company_task_id"):
        # A Task run is retried by starting the Task's next attempt, not on this ticket.
        return None
    run = await reader(run_id, session_id=session_id, user_id=user_id)
    raw = getattr(run, "status", None)
    mid_flight = [RunStatus.running.value, RunStatus.error.value]
    queued_continue = ((current.get("payload") or {}).get("continue") or {}).get("after_failure")
    if current.get("status") == "queued" and queued_continue:
        # A continue that was already accepted reads PENDING until a worker claims it.
        mid_flight.append(RunStatus.pending.value)
    if str(getattr(raw, "value", raw) or "").upper() not in mid_flight:
        return None
    conflict = continue_field_conflict(False, replace_original, additional_instructions, continue_payload.get("input"))
    if conflict is not None:
        raise HTTPException(status_code=400, detail=conflict)
    if continue_payload.get("input") is not None:
        # A requeue of this leg reads it to tell whether the leg already saved its input.
        seen = _count_user_messages(run, continue_payload["input"], component)
        continue_payload = {**continue_payload, "input_seen": seen}
    accepted = await acontinue_via_queue(
        queue_worker,
        run_id,
        continue_payload,
        stream_requested=stream_requested,
        component_type=component_type,
        component_id=component_id,
        after_failure=True,
    )
    if accepted is not None and accepted.get("outcome") == "stream_mismatch":
        raise HTTPException(
            status_code=409,
            detail=f"Run {run_id} was submitted without streaming; continue it with stream=false and poll the run",
        )
    if accepted is None or accepted.get("outcome") not in ("queued", "attach"):
        return None
    ticket = accepted.get("job") or {}
    if accepted["outcome"] == "queued" and ticket.get("session_id"):
        # A poll reads the run row, which says ERROR until a worker claims the ticket. PENDING, like
        # a queued run that has not started. Fenced on the failed attempt, so it cannot land over a
        # leg that has already started.
        from agno.run.status_persist import apersist_run_status

        try:
            await apersist_run_status(
                component,
                component_type,
                session_id=ticket["session_id"],
                run_id=run_id,
                fields={"status": RunStatus.pending.value},
                user_id=ticket.get("user_id"),
                expected_attempt=ticket.get("attempt"),
            )
        except Exception as e:
            log_warning(f"Job queue: PENDING stamp failed for the queued continue of run {run_id}: {e}")
    return accepted


CONTINUE_START_TIMEOUT_SECONDS = 30.0


def _count_user_messages(run: Any, content: Any, component: Any = None) -> int:
    # An Agent adds a continue's input under its own user role.
    role = getattr(component, "user_message_role", None) or "user"
    return sum(1 for m in getattr(run, "messages", None) or [] if m.role == role and m.content == content)


async def await_continued_leg(
    queue_worker: Any,
    component: Any,
    run_id: str,
    session_id: Optional[str],
    user_id: Optional[str],
    request: Any = None,
    start_timeout: float = CONTINUE_START_TIMEOUT_SECONDS,
) -> bool:
    """Wait for a queued continue to leave the queue. True when it did; False when the caller went
    away, or no worker started the leg within start_timeout (it may be queued behind another turn
    of its session). The leg runs on a worker either way.

    A ticket that cannot be read is not taken as finished: the run row decides then.
    """
    from agno.run.base import RunStatus

    loop = asyncio.get_running_loop()
    deadline = loop.time() + start_timeout
    interval = 0.1
    while True:
        if request is not None and await request.is_disconnected():
            return False
        ticket = None
        with contextlib.suppress(Exception):
            ticket = await queue_worker.store.get_job(run_id)
        status = (ticket or {}).get("status")
        if ticket is not None and status not in ("queued", "running"):
            return True
        if ticket is None:
            run = await component.aget_run_output(run_id, session_id=session_id, user_id=user_id)
            raw = getattr(run, "status", None)
            if str(getattr(raw, "value", raw) or "").upper() not in (RunStatus.running.value, RunStatus.pending.value):
                return True
        if status != "running" and loop.time() >= deadline:
            return False
        await asyncio.sleep(interval)
        interval = min(interval * 2, 1.0)


def validate_seam_input(component: Any, input: Any) -> None:
    """Mirror arun's input_schema validation at the durable seams: the inline
    non-stream path answers 400 on schema violations (InputCheckError /
    ValueError from the run dispatch), so a 202 for the same payload (failing
    only later, inside the worker) would be a contract divergence - and so
    would a different status. This helper used to answer 422 on the false
    premise that the inline path did; one payload, one status: 400."""
    schema = getattr(component, "input_schema", None)
    if schema is None:
        return
    from fastapi import HTTPException

    try:
        from agno.utils.agent import validate_input

        validate_input(input, schema)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Input failed schema validation: {str(e)[:300]}")


async def _atomic_append_run(
    component: Any, session_id: str, run_dict: Dict[str, Any], user_id: Optional[str]
) -> Optional[bool]:
    """Try the row-locked append-if-absent primitive on the component's db.

    Returns True (appended), False (run already present - a worker got there
    first and its row wins), or None (no primitive / no session row yet - the
    caller creates the session row via _ainsert_session_if_absent and
    retries, or uses the legacy create-and-save path on adapters without the
    primitives)."""
    db = getattr(component, "db", None)
    method = getattr(db, "append_run_to_session_if_absent", None) if db is not None else None
    if not callable(method):
        return None
    try:
        if inspect.iscoroutinefunction(method):
            return await method(session_id=session_id, run_dict=run_dict, user_id=user_id)
        return await asyncio.to_thread(method, session_id=session_id, run_dict=run_dict, user_id=user_id)
    except Exception as e:
        log_warning(f"Atomic run append failed; falling back to read-modify-write: {e}")
        return None


async def _ainsert_session_if_absent(component: Any, session: Any) -> Optional[bool]:
    """Try the insert-if-absent session primitive on the component's db.

    Returns True (inserted), False (a row already existed - the concurrent
    writer's row is authoritative), or None (no primitive / error - the
    caller must use the legacy create-and-save path)."""
    db = getattr(component, "db", None)
    method = getattr(db, "insert_session_if_absent", None) if db is not None else None
    if not callable(method):
        return None
    try:
        if inspect.iscoroutinefunction(method):
            return await method(session=session)
        return await asyncio.to_thread(method, session=session)
    except Exception as e:
        log_warning(f"Atomic session insert failed; falling back to read-modify-write: {e}")
        return None


async def _aappend_pending_run(
    component: Any,
    session_id: str,
    run_dict: Dict[str, Any],
    user_id: Optional[str],
    load_session: Callable[[], Awaitable[Any]],
) -> Optional[Any]:
    """Land a PENDING run via the atomic primitives; return the loaded session only when the caller must save it."""
    if await _atomic_append_run(component, session_id, run_dict, user_id) is not None:
        return None  # atomically landed (True) or a worker's row already won (False)
    # No session row yet: create it EMPTY via insert-if-absent, then retry the append.
    # Both steps decline to a concurrent winner, so the prepare never overwrites anyone.
    session = await load_session()
    if await _ainsert_session_if_absent(component, session) is not None:
        if await _atomic_append_run(component, session_id, run_dict, user_id) is not None:
            return None
    # Legacy create-and-save: adapters without the atomic primitives only
    return None if session.get_run(run_dict["run_id"]) is not None else session


async def aprepare_queued_run(
    component: Any,
    component_type: str,
    run_id: str,
    session_id: str,
    user_id: Optional[str],
    input: Any,
    media: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Persist the PENDING run row after a successful enqueue so pollers find
    the run immediately. Idempotent: if a worker already started (and possibly
    finished) this run between enqueue and this write, the existing row wins -
    it is never overwritten with PENDING.

    Atomic end to end on adapters with the primitives: the run lands via the
    row-locked append-if-absent, and a missing session row is created EMPTY
    with insert-if-absent first, then appended into - never a whole-session
    save. This is what lets the worker claim immediately (no accept grace):
    whoever reaches the append first wins, and a worker completing the run
    concurrently can never be clobbered back to PENDING. Adapters without
    the primitives keep the legacy create-and-save path (narrow unlocked
    read-check-save window, documented)."""
    from agno.run.base import RunStatus
    from agno.run.status_persist import component_hook

    prepare_hook = component_hook(component, "_aprepare_pending_run")
    if component_type == "agent" and prepare_hook is not None:
        # Sandbox runs record their attachments on the pending row so the claim sees the same input.
        await prepare_hook(run_id, session_id, user_id, input, queued=True, **({"media": media} if media else {}))
    elif component_type == "agent":
        from agno.agent._session import asave_run, asave_session
        from agno.agent._storage import aread_or_create_session, update_metadata
        from agno.run.agent import RunInput, RunOutput

        run_response_early = RunOutput(
            run_id=run_id,
            session_id=session_id,
            agent_id=getattr(component, "id", None),
            agent_name=getattr(component, "name", None),
            user_id=user_id,
            # RunOutput.input is a RunInput; a raw value would make to_dict()
            # raise inside the session save and the PENDING row would never
            # land (silently - pollers 404 and the attempt stamp finds no row)
            input=RunInput(input_content=input),
            status=RunStatus.pending,
            # 0 marks a durable queue ticket's row before any claim; in-process rows stay None.
            queue_attempt=0,
        )

        async def load_agent_session() -> Any:
            agent_session = await aread_or_create_session(component, session_id=session_id, user_id=user_id)
            update_metadata(component, session=agent_session)
            return agent_session

        session = await _aappend_pending_run(
            component, session_id, run_response_early.to_dict(), user_id, load_agent_session
        )
        if session is None:
            return
        from agno.session._utils import resolve_run_index

        session.upsert_run(run=run_response_early)
        # Session row FIRST: on FK-backed runs tables (v3) the run insert is
        # rejected until its session row exists, and asave_run only logs the
        # failure - the 202'd run would be unpollable. Same order as the
        # normal producer flow (asave_session, then asave_run with index).
        run_index = resolve_run_index(session, run_response_early)
        await asave_session(component, session=session)
        await asave_run(component, run=run_response_early, session_id=session_id, user_id=user_id, run_index=run_index)
    elif component_type == "team":
        from agno.run.team import TeamRunInput, TeamRunOutput
        from agno.team._session import asave_run as team_asave_run
        from agno.team._session import asave_session as team_asave_session
        from agno.team._storage import _aread_or_create_session, _update_metadata

        team_run_early = TeamRunOutput(
            run_id=run_id,
            session_id=session_id,
            team_id=getattr(component, "id", None),
            team_name=getattr(component, "name", None),
            user_id=user_id,
            input=TeamRunInput(input_content=input),
            status=RunStatus.pending,
            queue_attempt=0,
        )

        async def load_team_session() -> Any:
            loaded = await _aread_or_create_session(component, session_id=session_id, user_id=user_id)
            _update_metadata(component, session=loaded)
            return loaded

        team_session = await _aappend_pending_run(
            component, session_id, team_run_early.to_dict(), user_id, load_team_session
        )
        if team_session is None:
            return
        from agno.session._utils import resolve_run_index

        team_session.upsert_run(run_response=team_run_early)
        # Session row first - see the agent branch for the FK rationale
        team_run_index = resolve_run_index(team_session, team_run_early)
        await team_asave_session(component, session=team_session)
        await team_asave_run(
            component, run=team_run_early, session_id=session_id, user_id=user_id, run_index=team_run_index
        )
    elif component_type == "workflow":
        from datetime import datetime

        from agno.run.workflow import WorkflowRunOutput

        workflow_run_early = WorkflowRunOutput(
            run_id=run_id,
            input=input,
            session_id=session_id,
            user_id=user_id,
            workflow_id=getattr(component, "id", None),
            workflow_name=getattr(component, "name", None),
            created_at=int(datetime.now().timestamp()),
            status=RunStatus.pending,
            queue_attempt=0,
        )

        async def load_workflow_session() -> Any:
            loaded, _, _ = await component._aload_or_create_session(
                session_id=session_id, user_id=user_id, session_state=None
            )
            return loaded

        workflow_session = await _aappend_pending_run(
            component, session_id, workflow_run_early.to_dict(), user_id, load_workflow_session
        )
        if workflow_session is None:
            return
        workflow_session.upsert_run(run=workflow_run_early)
        # Session row first, then the run row with its resolved index: the
        # workflow's own combined persist helper (FK-safe on v3 - a bare
        # asave_run against a missing session row is rejected and only logged)
        # asave_* absorbs a sync DB; branching would take the sync media path, which raises on an async backend.
        await component._apersist_session_and_run(workflow_session, workflow_run_early)
    else:
        raise ValueError(f"Unknown component type: {component_type}")


async def aprepare_queued_agent_run(
    agent: Any, run_id: str, session_id: str, user_id: Optional[str], input: Any
) -> None:
    """Back-compat wrapper; see aprepare_queued_run."""
    await aprepare_queued_run(agent, "agent", run_id, session_id, user_id, input)


async def aprepare_accepted_or_abort(
    queue_worker: Any,
    component: Any,
    component_type: str,
    run_id: str,
    session_id: str,
    user_id: Optional[str],
    input: Any,
    media: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Post-enqueue prepare under the acceptance invariant: once the ticket
    committed, every response must either ACKNOWLEDGE the durable acceptance
    (202/tail) or first make the ticket permanently non-executable. The old
    behavior violated it in both directions - a prepare failure 500ed while
    the queued ticket stayed claimable (the client retries a run that is
    already executing), and nothing recorded that the acceptance was aborted.

    On prepare failure:
    - CAS-cancel the still-waiting ticket (cancel_job on queued). If the
      tombstone lands, nothing will ever execute: raise an honest 500. The
      ticket reads CANCELLED with the abort reason in the response; the
      stream view (registered pre-prepare on stream seams) is closed so
      tails do not idle.
    - If the cancel loses (a worker already claimed the ticket), the run IS
      executing and the worker's claim-time ensure guarantees the run row:
      swallow the prepare failure and acknowledge. A 500 here would be the
      lie - the work happens anyway.
    """
    try:
        await aprepare_queued_run(
            component, component_type, run_id, session_id, user_id, input, **({"media": media} if media else {})
        )
    except Exception as e:
        cancelled = False
        with contextlib.suppress(Exception):
            cancelled = bool(await queue_worker.store.cancel_job(run_id))
        if not cancelled:
            log_warning(
                f"Run {run_id}: accept-time prepare failed ({e}) but the ticket is already "
                "claimed - acknowledging; the worker's claim-time ensure owns the run row"
            )
            return
        from fastapi import HTTPException

        from agno.os.event_streams import get_event_stream
        from agno.run.base import RunStatus

        with contextlib.suppress(Exception):
            # Stream seams register the run before preparing; the tombstoned
            # acceptance must close that view or tails idle to timeout
            event_stream = get_event_stream()
            await event_stream.register_run(run_id, RunStatus.pending)
            await asyncio.shield(event_stream.complete_run(run_id, RunStatus.cancelled))
        log_error(f"Run {run_id}: acceptance aborted - run-row prepare failed ({e}); ticket cancelled")
        # The detail names the exception TYPE only: prepare failures are
        # store failures, and their str() carries driver internals
        # (connection strings, SQL fragments, hostnames) that belong in the
        # server log above, never on the wire.
        raise HTTPException(
            status_code=500,
            detail=f"Run acceptance aborted: the run row could not be prepared ({type(e).__name__}); "
            "the queued job was cancelled and will not execute. Retry the submission.",
        )

    log_info(f"{component_type.capitalize()} queued: {getattr(component, 'id', component_type)} run={run_id}")


async def aaccept_queued_run(
    queue_worker: Any,
    component: Any,
    component_type: str,
    component_id: str,
    run_id: str,
    session_id: str,
    user_id: Optional[str],
    payload: Dict[str, Any],
    max_attempts: Optional[int] = None,
    idempotency_key: Optional[str] = None,
    media: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Accept a run on the durable queue: its ticket, then its PENDING run row, then the worker's wake.

    One sequence for every door that queues a run. Returns the store's enqueue result. Only an
    accepted ticket gets a run row and a wake: a full queue or a duplicate key leaves nothing
    behind, and the caller answers from ``reason`` and ``job``. A streaming payload is registered
    in the event stream before the prepare, so a tail attached at once finds the run.
    ``max_attempts`` overrides the queue's own for this ticket. ``media`` is stored on the PENDING
    run row. The prepare failing raises as aprepare_accepted_or_abort does, with the ticket cancelled.
    """
    from agno.db.schemas.jobs import QueuedJob

    job = QueuedJob(
        id=run_id,
        component_type=component_type,
        component_id=component_id,
        session_id=session_id,
        user_id=user_id,
        payload=payload,
        max_attempts=queue_worker.config.max_attempts if max_attempts is None else max_attempts,
        deployment_id=queue_worker.config.deployment_id,
        idempotency_key=idempotency_key,
    ).to_dict()
    result = await aenqueue_ticket(queue_worker, job, component)
    if not result["accepted"]:
        return result
    if payload.get("stream"):
        from agno.os.event_streams import get_event_stream
        from agno.run.base import RunStatus

        # Fail-open: the ticket is committed, and a tail degrades to the stored run
        with contextlib.suppress(Exception):
            await get_event_stream().register_run(run_id, RunStatus.pending)
    await aprepare_accepted_or_abort(
        queue_worker, component, component_type, run_id, session_id, user_id, payload.get("input"), media=media
    )
    wake_queue_worker(queue_worker)
    return result


def ticket_matches_caller(
    job: Dict[str, Any],
    component_type: str,
    component_id: Optional[str],
    session_id: Optional[str],
    user_id: Optional[str],
    *,
    user_scoped: bool,
) -> bool:
    """Whether a run ticket belongs to the path component, the named session and, when scoped, the caller."""
    if job.get("job_type", "run") != "run" or job.get("component_type") != component_type:
        return False
    if component_id is not None and job.get("component_id") != component_id:
        return False
    if session_id is not None and job.get("session_id") != session_id:
        return False
    # Same visibility predicate as the session read: (user_id == scoped) OR
    # row user is NULL. A ticket owned by a DIFFERENT user stays hidden.
    # Unscoped mode applies no user filter, exactly like the session read.
    return not (user_scoped and job.get("user_id") is not None and job.get("user_id") != user_id)


async def aedit_queued_run(
    queue_worker: Any,
    component_type: str,
    component_id: str,
    run_id: str,
    input: Any,
    session_id: Optional[str],
    user_id: Optional[str],
    *,
    user_scoped: bool,
) -> Dict[str, Any]:
    """Edit a queued run for the run routes, or raise the HTTP error that says why not.

    404 for a run with no ticket the caller can see, 409 once the run has
    started or settled or was sent to a run as a steer, 501 when the queue
    store cannot edit a ticket or the agent runs in a sandbox."""
    from fastapi import HTTPException

    if user_scoped and not session_id:
        from agno.os.middleware.user_scope import SESSION_ID_REQUIRED

        raise HTTPException(status_code=400, detail=SESSION_ID_REQUIRED)
    job = None
    if queue_worker is not None:
        job = await queue_worker.store.get_job(run_id)
    if job is None or not ticket_matches_caller(
        job, component_type, component_id, session_id, user_id, user_scoped=user_scoped
    ):
        raise HTTPException(status_code=404, detail="Queued run not found")
    if not callable(getattr(queue_worker.store, "edit_job", None)):
        raise HTTPException(status_code=501, detail="The queue store does not support editing a queued run")
    if not payload_is_queueable(input):
        raise HTTPException(status_code=400, detail="Input must be JSON-serializable")
    try:
        edited = await queue_worker.aedit_queued(run_id, input)
    except NotImplementedError as e:
        raise HTTPException(status_code=501, detail=str(e))
    if edited is None:
        from agno.db.schemas.jobs import STEERED_INTO_PAYLOAD_KEY

        try:
            refused = await queue_worker.store.get_job(run_id)
        except Exception:
            refused = None
        steered_into = ((refused or {}).get("payload") or {}).get(STEERED_INTO_PAYLOAD_KEY)
        if (refused or {}).get("status") == "queued" and isinstance(steered_into, dict):
            # The run it was sent to holds the input it had then: see job_is_editable.
            target = steered_into.get("run_id")
            raise HTTPException(
                status_code=409,
                detail=f"Run {run_id} was sent to run {target} as a steer and can no longer be edited",
            )
        raise HTTPException(status_code=409, detail="Run is no longer waiting in the queue and cannot be edited")
    return {"run_id": run_id, "session_id": edited["session_id"], "status": "PENDING"}


async def aticket_poll_fallback(
    queue_worker: Any,
    run_id: str,
    session_id: str,
    component_type: str,
    component_id: Optional[str],
    user_id: Optional[str],
    *,
    user_scoped: bool,
) -> Optional[Dict[str, Any]]:
    """Tenant-authorized ticket view for run polls that found no run row.

    The acceptance is the committed ticket, but the run row lands a beat
    later (accepting request's prepare, or the worker's claim-time ensure) -
    and a dead router can widen that beat to the next claim. A poll 404ing
    inside it reports a real, accepted run as nonexistent. When the session
    yields no run, the poll consults the ticket instead and answers with the
    202-shaped body.

    Every identity check fails CLOSED (None = keep the 404): the ticket must
    be a run, belong to the path component and the queried session, and -
    when ``user_scoped`` - be visible to the scoped user under the same
    predicate the session read uses (owner match, or an ownerless ticket).
    A guessable run_id must not leak another tenant's run existence.

    ``user_scoped`` is the explicit scoping mode (required keyword so no
    caller can leave it implicit): ``get_scoped_user_id`` returns None for
    BOTH an admin/unscoped principal (no filtering anywhere - the session
    read this fallback mirrors applies none) and would be
    indistinguishable from an anonymous owner value. Pass
    ``user_scoped=False`` for the former; ``user_id`` is then ignored.
    Treating None as an owner value here used to 404 accepted user-owned
    runs for every admin poll inside the ticket-before-run-row window.
    """
    if queue_worker is None:
        return None
    job = None
    with contextlib.suppress(Exception):
        job = await queue_worker.store.get_job(run_id)
    # The poll always names its session: a missing one fails closed here.
    if (
        job is None
        or session_id is None
        or not ticket_matches_caller(job, component_type, component_id, session_id, user_id, user_scoped=user_scoped)
    ):
        return None
    status = ticket_status_to_api(job.get("status", ""))
    if status is None:
        return None
    body: Dict[str, Any] = {"run_id": run_id, "session_id": session_id, "status": status}
    if status == "ERROR" and job.get("error"):
        body["content"] = job["error"]
    if status == "CANCELLED" and not job.get("attempt"):
        # A cancelled ticket that no worker ever claimed: the run never
        # started. Claimed tickets always carry a run row, so a cancelled
        # one reaching this fallback is by construction pre-execution.
        from agno.run.base import CancellationStage

        body["cancellation_stage"] = CancellationStage.pending.value
    return await aattach_waiting_on(queue_worker, run_id, body)


def warn_unfenced_session_stores(agent_os: Any) -> None:
    """Loud-degrade for durable queues over session stores without the atomic
    run-persistence primitives.

    The fencing architecture - zombie/attempt fences, the worker's RUNNING
    and attempt stamps, the terminal-row guard's atomic path - lives in the
    session store's ``update_run_in_session``. Only the Postgres adapters and
    InMemoryDb implement it; on any other store the stamps are silently skipped and the
    transitions fall back to unfenced whole-session saves. That must never
    be silent. (Implementing the primitive family per adapter - option B -
    is parked, evidence-gated: it becomes cheap after the runs/sessions
    denormalization, and Redis-as-session-store is not currently a launch
    configuration. See the reliability ledger.)"""
    unfenced = set()
    for registry in (agent_os.agents, agent_os.teams, agent_os.workflows):
        for component in registry or []:
            component_db = getattr(component, "db", None)
            if component_db is not None and not callable(getattr(component_db, "update_run_in_session", None)):
                unfenced.add(type(component_db).__name__)
    # Db-backed (components API) components are rehydrated with the AgentOS
    # db as their session store, so it is a queue session store too even
    # when no code-registered component uses it
    os_db = getattr(agent_os, "db", None)
    if os_db is not None and not callable(getattr(os_db, "update_run_in_session", None)):
        unfenced.add(type(os_db).__name__)
    if unfenced:
        log_warning(
            f"Durable queue over session store(s) without atomic run persistence: {', '.join(sorted(unfenced))}. "
            "On these components' runs, status transitions are UNFENCED (no zombie/attempt fencing - a swept "
            "worker's late writes can collide with a retry's) and the worker's RUNNING and attempt stamps are "
            "SKIPPED (queued runs poll PENDING while executing). Acceptance and terminal error persistence "
            "still work via the whole-session fallback. Use a Postgres session store for production "
            "deployments of the durable queue."
        )


def warn_unfenced_eval_stores(agent_os: Any) -> None:
    """Loud-degrade for durable queues over eval stores without the atomic
    eval-row primitive, as warn_unfenced_session_stores does for runs: only
    the Postgres adapters implement ``update_eval_run_data_in_attempt``."""
    from agno.remote.base import RemoteDb

    unfenced = set()
    for dbs in (getattr(agent_os, "dbs", None) or {}).values():
        for eval_db in dbs:
            # A RemoteDb writes its eval runs on the remote AgentOS, never here
            if isinstance(eval_db, RemoteDb):
                continue
            if not callable(getattr(eval_db, "update_eval_run_data_in_attempt", None)):
                unfenced.add(type(eval_db).__name__)
    if unfenced:
        log_warning(
            f"Durable queue over eval store(s) without atomic eval run persistence: {', '.join(sorted(unfenced))}. "
            "On these stores, queued eval suite result writes are UNFENCED (no attempt fencing - a swept "
            "worker's late writes can collide with a retry's); the worker's lease check still runs before each "
            "write. Use a Postgres eval store for production deployments of the durable queue."
        )


@contextlib.asynccontextmanager
async def queue_lifespan(app: Any, agent_os: Any):
    """Start and stop the durable job queue worker (one per replica)."""
    from agno.os.event_streams import InMemoryEventStream, get_event_stream
    from agno.run.cancel import get_cancellation_manager
    from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager

    config: QueueConfig = agent_os.queue
    store = resolve_queue_store(config, agent_os.db)
    warn_unfenced_session_stores(agent_os)
    warn_unfenced_eval_stores(agent_os)

    if isinstance(get_event_stream(), InMemoryEventStream):
        log_info("Queued-run streams are replica-local; configure queue.redis for cross-replica streaming.")
    if isinstance(get_cancellation_manager(), InMemoryRunCancellationManager):
        log_info("Run cancels are replica-local; configure queue.redis for a cancel to reach a run on another replica.")

    async def resolve_component(
        component_type: str, component_id: str, scope: Optional[Dict[str, Any]] = None
    ) -> Optional[Union["QueueableComponent", UnbuildableComponent]]:
        from agno.registry._reserved import RESERVED_MEMBER_IDS

        if component_id in RESERVED_MEMBER_IDS:
            return None
        registry: Optional[Sequence["RegisteredComponent"]] = {
            "agent": agent_os.agents,
            "team": agent_os.teams,
            "workflow": agent_os.workflows,
        }.get(component_type)
        resolved: Optional[Union["QueueableComponent", UnbuildableComponent]] = None
        from agno.agent import Agent, AgentFactory
        from agno.team import Team, TeamFactory
        from agno.workflow import Workflow, WorkflowFactory

        scope = scope or {}
        # The ticket's source is authoritative in every direction: a
        # db-sourced ticket must not run a registry component that a newer
        # deploy registered under the same id, a factory-sourced ticket runs
        # only through a factory, and vice versa below
        from_db = scope.get("source") == "db"
        from_factory = scope.get("source") == "factory"
        for candidate in [] if from_db else registry or []:
            if getattr(candidate, "id", None) != component_id:
                continue
            is_factory = isinstance(candidate, (AgentFactory, TeamFactory, WorkflowFactory))
            if is_factory != from_factory:
                # A factory needs the request context the door stamped; a
                # ticket without one (registry-sourced, pre-scope) cannot
                # build the component. Return, never fall through: the db
                # block below would otherwise execute a db component that
                # merely shares the factory's id (the HTTP loader has the
                # same shape and never reaches its db block on a factory hit)
                return None
            if isinstance(candidate, (AgentFactory, TeamFactory, WorkflowFactory)):
                resolved = await aresolve_factory_from_scope(candidate, component_type, scope.get("context"))
                break
            if isinstance(candidate, (Agent, Team, Workflow)):
                # Fresh copy per execution, mirroring the HTTP path: queued
                # runs must not share mutable state with concurrent runs on
                # the registry instance
                try:
                    resolved = candidate.deep_copy()
                except Exception:
                    resolved = candidate
            else:
                resolved = candidate
            break
        if resolved is None and agent_os.db is not None and from_db:
            # Off-registry: the accepting endpoint rehydrated the component
            # from the db (components API / version pin). Replay that load
            # under the scope stamped on the ticket so the worker executes
            # the same owner-scoped, same-version component the door
            # admitted. published_only keeps the run endpoints' default: an
            # unpinned load takes the published version; a pinned version
            # was already authorized (draft preview) at accept time.
            # Registry-sourced tickets never take this path: a replica
            # missing the registry entry must not run a db component that
            # merely shares its id.
            from agno.exceptions import ComponentRehydrationError
            from agno.os.utils import get_agent_by_id_async, get_team_by_id_async, get_workflow_by_id_async

            try:
                if component_type == "agent":
                    resolved = await get_agent_by_id_async(
                        component_id,
                        None,
                        db=agent_os.db,
                        registry=getattr(agent_os, "registry", None),
                        version=scope.get("version"),
                        create_fresh=True,
                        user_id=scope.get("user_id"),
                    )
                elif component_type == "team":
                    resolved = await get_team_by_id_async(
                        component_id,
                        None,
                        db=agent_os.db,
                        registry=getattr(agent_os, "registry", None),
                        version=scope.get("version"),
                        create_fresh=True,
                        user_id=scope.get("user_id"),
                    )
                elif component_type == "workflow":
                    resolved = await get_workflow_by_id_async(
                        component_id,
                        None,
                        db=agent_os.db,
                        registry=getattr(agent_os, "registry", None),
                        version=scope.get("version"),
                        create_fresh=True,
                        user_id=scope.get("user_id"),
                    )
            except ComponentRehydrationError as e:
                log_error(
                    f"Job queue: {component_type}/{component_id} has a stored config that cannot be rehydrated "
                    f"(scope={scope}); a redeploy will not fix it, the config must: {e}"
                )
                resolved = None
            except Exception as e:
                log_error(
                    f"Job queue: could not rehydrate {component_type}/{component_id} from the db (scope={scope}): {e}"
                )
                resolved = None
        if isinstance(resolved, Agent) and (resolved.filesystem or resolved.tools):
            # Same isolation policy the HTTP door applies to every resolved
            # agent: a rehydrated agent's unset filesystem would otherwise
            # default to shared across users
            from agno.agent import _init as agent_init

            agent_init.apply_filesystem_user_isolation(
                resolved, bool(getattr(app.state, "user_isolation_enabled", False))
            )
        if isinstance(resolved, Team):
            # Mirror the HTTP path's per-request copy: member HITL continue
            # reloads member tool state from the DB and depends on this - the
            # registry instance carries the class default (False)
            resolved.store_member_responses = True
        return resolved

    worker = QueueWorker(
        store=store,
        resolve_component=resolve_component,
        config=config,
        stop_timeout=resolve_stop_timeout(config),
        auto_provision=getattr(agent_os, "auto_provision_dbs", True),
        authorization_app=app,
    )
    worker._company_db = getattr(agent_os, "_company_db", None)
    worker._company_schedule_db = agent_os.db
    if callable(getattr(agent_os, "_sandboxed_agents", None)):
        worker._sandbox_agents = agent_os._sandboxed_agents()

    def resolve_eval_suite_handles() -> Tuple[Any, Any, Any, Any]:
        # Read at each claim, as resolve_component reads the registry, so
        # a resync is seen
        return (
            getattr(agent_os, "dbs", {}),
            getattr(agent_os, "_agents", None) or None,
            getattr(agent_os, "_teams", None) or None,
            getattr(agent_os, "_eval_suites", None),
        )

    worker._resolve_eval_suite_handles = resolve_eval_suite_handles
    app.state.queue_worker = worker
    set_active_queue_worker(worker)
    try:
        # start() sits INSIDE the try: it registers nothing itself (both
        # registrations happen above), but if it ever grows a failure mode,
        # the finally is what clears the active-worker registration and
        # stops whatever half-started. Previously an exception in the app
        # body leaked a running worker and a stale registration - the
        # inline-door admission gate then consulted a dead worker's store
        # forever.
        await worker.start()
        yield
    finally:
        set_active_queue_worker(None)
        await worker.stop()
