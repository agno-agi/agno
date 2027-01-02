import asyncio
import contextlib
import inspect
from contextlib import asynccontextmanager
from functools import partial
from os import getenv
from time import monotonic
from typing import TYPE_CHECKING, Any, Dict, FrozenSet, Iterator, List, Literal, Optional, Sequence, Set, Tuple, Union
from uuid import uuid4

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from httpx import HTTPStatusError
from rich import box
from rich.panel import Panel
from starlette.requests import Request
from starlette.routing import Route

from agno.agent import Agent, AgentFactory, RemoteAgent
from agno.agent.protocol import AgentProtocol
from agno.agents.base import BaseExternalAgent
from agno.db.base import AsyncBaseDb, BaseDb
from agno.db.utils import database_error_message
from agno.eval.suite import EvalSuite
from agno.exceptions import AgentBusyError, AgnoError, MigrationRequiredError, SessionBusyError
from agno.job_queue import QueueConfig
from agno.knowledge.knowledge import Knowledge
from agno.media.storage.base import AsyncMediaStorage, MediaStorage
from agno.os.config import (
    AgentOSConfig,
    AuthorizationConfig,
    CompanyDomainConfig,
    CompanySectionConfig,
    CORSConfig,
    DatabaseConfig,
    EvalsConfig,
    EvalsDomainConfig,
    KnowledgeConfig,
    KnowledgeDatabaseConfig,
    KnowledgeDomainConfig,
    KnowledgeInstanceConfig,
    LearningConfig,
    LearningDomainConfig,
    MCPConfig,
    MemoryConfig,
    MemoryDomainConfig,
    MetricsConfig,
    MetricsDomainConfig,
    SessionConfig,
    SessionDomainConfig,
    TracesConfig,
    TracesDomainConfig,
)
from agno.os.event_streams import BaseEventStream, set_event_stream
from agno.os.interfaces.base import BaseInterface
from agno.os.job_queue import apply_queue_config, queue_lifespan
from agno.os.middleware.cors import OriginPolicy
from agno.os.router import get_base_router, get_info_router, get_websocket_router
from agno.os.routers.agents import get_agent_router
from agno.os.routers.approvals import get_approval_router
from agno.os.routers.components import get_components_router
from agno.os.routers.database import get_database_router
from agno.os.routers.evals import get_eval_router
from agno.os.routers.filesystem import get_filesystem_router
from agno.os.routers.health import get_health_router
from agno.os.routers.home import get_home_router
from agno.os.routers.job_queue import get_queue_router
from agno.os.routers.knowledge import get_knowledge_router
from agno.os.routers.learnings import get_learnings_router
from agno.os.routers.media import get_media_router
from agno.os.routers.memory import get_memory_router
from agno.os.routers.metrics import get_metrics_router
from agno.os.routers.registry import get_registry_router
from agno.os.routers.schedules import get_schedule_router
from agno.os.routers.service_accounts import get_service_accounts_router
from agno.os.routers.session import get_session_router
from agno.os.routers.teams import get_team_router
from agno.os.routers.traces import get_traces_router
from agno.os.routers.workflows import get_workflow_router
from agno.os.settings import AgentOSSettings
from agno.os.settings import AgnoAPISettings as AgnoAPISettings
from agno.os.utils import (
    _generate_knowledge_id,
    _is_cors_middleware,
    collect_components_from_os,
    collect_mcp_tools_from_registry,
    collect_mcp_tools_from_team,
    collect_mcp_tools_from_workflow,
    find_conflicting_routes,
    flatten_routes,
    get_metrics_calculation,
    has_metrics_lock_row,
    load_yaml_config,
    resolve_origins,
    setup_tracing_for_os,
    stop_metrics_refresh_on_read,
    update_cors_middleware,
)
from agno.registry import Registry
from agno.registry._reserved import _listed
from agno.remote.base import RemoteDb, RemoteKnowledge
from agno.team import RemoteTeam, Team, TeamFactory
from agno.utils.log import log_debug, log_error, log_info, log_warning
from agno.utils.string import generate_id, generate_id_from_name
from agno.workflow import RemoteWorkflow, Workflow, WorkflowFactory

if TYPE_CHECKING:
    # Typed for static checkers only -- fastmcp is an optional extra, so importing it at
    # runtime here would break `import agno.os` when the extra is not installed.
    from fastmcp.server.auth import AuthProvider

    from agno.fs import FileSystem
    from agno.goals import Goal, GoalsConfig
    from agno.os.authz.audit import AuditSink
    from agno.os.authz.authorization import Authorization
    from agno.os.authz.provider import AuthorizationProvider
    from agno.os.authz.user_directory import UserDirectory
    from agno.os.diagnostics import DiagnosticReport
    from agno.os.manager import OSManager
    from agno.os.manager.manager import _Manager
    from agno.os.schema import FileSystemConfig

# FastAPI 0.142.0 added the telemetry argument; earlier versions reject it
_FASTAPI_SUPPORTS_TELEMETRY = "telemetry" in inspect.signature(FastAPI.__init__).parameters


def _agno_tracing_is_active() -> bool:
    try:
        from agno.tracing.setup import is_agno_tracing_active
    except ImportError:
        return False
    return is_agno_tracing_active()


@asynccontextmanager
async def mcp_lifespan(_, mcp_tools):
    """Manage MCP connection lifecycle inside a FastAPI app"""
    for tool in mcp_tools:
        await tool.connect()

    yield

    for tool in mcp_tools:
        await tool.close()


@asynccontextmanager
async def manager_lifespan(app: FastAPI, agent_os: "AgentOS"):
    """Give Super Agent the served app: its tools start background runs through this app's run routes."""
    from agno.os.manager.finished_work import FinishedWorkReports
    from agno.run.background import _requester_listeners

    agent_os._manager_app = app
    proactive_lookup: Optional[asyncio.Task] = None
    if agent_os._manager is not None and agent_os._manager.config.proactive is not None:
        from agno.os.manager.proactive import _acheck_destination, _missing

        missing = _missing(agent_os)
        if missing is not None:
            log_info(f"Super Agent's proactive checks are off: {missing}")
        else:
            # The channel is looked up in the background, so startup does not wait on Slack.
            proactive_lookup = asyncio.create_task(_acheck_destination(agent_os))
    # Told when work a conversation started ends, by the durable queue and by runs in this process.
    report_finished_work = FinishedWorkReports(agent_os, app)
    _requester_listeners.append(report_finished_work)
    try:
        yield
    finally:
        if proactive_lookup is not None:
            proactive_lookup.cancel()
        _requester_listeners.remove(report_finished_work)
        agent_os._manager_app = None


@asynccontextmanager
async def _mcp_sign_in_lifespan(app: FastAPI, agent_os: "AgentOS"):
    """Read the effective REST credentials after the app's middleware has been installed."""
    from agno.os.mcp_auth_agno import AgentOSAuth

    if isinstance(agent_os.mcp_auth, AgentOSAuth):
        agent_os.mcp_auth._bind_to_app(app, agent_os.mcp_auth_exempt_paths())
        if agent_os.mcp_auth._unavailable:
            log_error(f"MCP sign-in unavailable: {agent_os.mcp_auth._unavailable}")
    yield


@asynccontextmanager
async def http_client_lifespan(_):
    """Manage httpx client lifecycle for proper connection pool cleanup."""
    from agno.utils.http import aclose_default_clients

    yield

    await aclose_default_clients()


@asynccontextmanager
async def agent_os_telemetry_lifespan(_, agent_os: "AgentOS"):
    """Emit launch telemetry after the serving worker has started.

    Best-effort: a telemetry failure (including a failed import of the
    telemetry client) must not stop the server from starting.
    """
    try:
        from agno.api.os import OSLaunch, log_os_telemetry

        log_os_telemetry(launch=OSLaunch(os_id=agent_os.id, data=agent_os._get_telemetry_data()))
    except Exception as e:
        log_debug(f"Could not send AgentOS launch telemetry: {type(e).__name__}")
    yield


async def _drain_cancel_persist_tasks(timeout: float = 30.0) -> None:
    """Await in-flight cancel-persist writes before databases close on shutdown."""
    from agno.agent._run import _background_tasks as agent_tasks
    from agno.team._run import _background_tasks as team_tasks
    from agno.workflow.workflow import _workflow_background_tasks as workflow_tasks

    # Re-snapshot until the sets drain (a disconnect handled mid-shutdown can schedule
    # another persist), bounded by timeout so it never hangs shutdown.
    deadline = asyncio.get_running_loop().time() + timeout
    while True:
        pending = {t for t in (*agent_tasks, *team_tasks, *workflow_tasks) if not t.done()}
        if not pending:
            return
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            # Cancel stragglers NOW, while the pool is still open, so their
            # CancelledError handlers can persist a terminal status. Without
            # this they are cancelled at loop teardown - AFTER _close_databases
            # - and their persists silently hit a closed pool.
            log_warning(
                f"Drain timeout: cancelling {len(pending)} background task(s) so terminal "
                "statuses persist before database shutdown"
            )
            for task in pending:
                task.cancel()
            with contextlib.suppress(Exception):
                await asyncio.wait(pending, timeout=5.0)
            return
        await asyncio.wait(pending, timeout=remaining)


def _error_body(detail: str, exc: BaseException) -> Dict[str, Any]:
    """Build the JSON error body, carrying the error's identity when the exception has one.

    ``AgnoError`` subclasses (and ``AgnoHTTPException``, which wraps them) expose ``error_id``
    and a type so clients can branch on the kind of failure rather than on ``detail`` text.
    """
    body: Dict[str, Any] = {"detail": detail}
    error_id = getattr(exc, "error_id", None)
    if error_id:
        body["error_id"] = error_id
        body["error_type"] = getattr(exc, "error_type", None) or getattr(exc, "type", None)
    return body


@asynccontextmanager
async def interface_lifespan(_, agent_os: "AgentOS"):
    """Starts the interfaces' background work on startup and closes their running work (e.g. A2A tasks) on shutdown."""
    for interface in agent_os.interfaces:
        await interface.astart()

    yield

    for interface in agent_os.interfaces:
        await interface.aclose()


@asynccontextmanager
async def db_lifespan(app: FastAPI, agent_os: "AgentOS"):
    """Initializes databases in the event loop and closes them on shutdown."""
    # Database initialization creates the parent table, so detect a fresh install first.
    create_credentials = await agent_os._should_provision_credentials()
    access_check = None
    try:
        if agent_os.auto_provision_dbs:
            # Create the catalog under the page coordinator's lock before general provisioning.
            startup_at = getattr(app.state, "_agno_startup_at", monotonic())
            for knowledge in agent_os._page_collections():
                # Honor setup in a custom lifespan, but revalidate on a later startup.
                if getattr(knowledge, "_page_setup_at", 0) >= startup_at and getattr(knowledge, "_page_ready", False):
                    continue
                try:
                    await knowledge.asetup()
                except MigrationRequiredError as exc:
                    from packaging.version import Version

                    from agno.db.migrations.manager import MigrationManager

                    # Keep the migration endpoint reachable on upgrade. A current but broken catalog must still fail.
                    db = knowledge.db
                    if not isinstance(db, BaseDb):
                        raise
                    version = db.get_latest_schema_version(db.knowledge_table_name)
                    if not version or Version(version) >= MigrationManager(db).latest_schema_version:
                        raise
                    log_warning(f"Deferring knowledge setup for {knowledge.name!r} until migration: {exc}")
                except Exception:
                    log_error(f"Failed to prepare knowledge storage for {knowledge.name!r}")
                    raise

            agent_os._initialize_sync_databases()
            await agent_os._initialize_async_databases()
        await agent_os._acheck_sandbox_tables()
        # Reports what each sandboxed agent's GitHub token reaches. Start-up does not wait for it.
        access_check = asyncio.create_task(agent_os._alog_repository_access())

        if agent_os._authz_role_store is not None:
            # Roles an async database deferred are stored first, so the policy check sees them too
            await agent_os._authz_role_store._aapply_pending_setup()
            await agent_os._ainitialize_service_accounts(app, create_credentials=create_credentials)

        yield

        # A failed startup must not drain other apps' background tasks.
        await _drain_cancel_persist_tasks()
    finally:
        if access_check is not None:
            access_check.cancel()
        await agent_os._close_databases()


@asynccontextmanager
async def scheduler_lifespan(app: FastAPI, agent_os: "AgentOS"):
    """Start and stop the scheduler poller."""
    from agno.scheduler import ScheduleExecutor, SchedulePoller

    if agent_os._scheduler_base_url is None:
        log_info(
            "scheduler_base_url not set, using default http://127.0.0.1:7777. "
            "If your server is running on a different port, set scheduler_base_url to match."
        )
    base_url = agent_os._scheduler_base_url or "http://127.0.0.1:7777"
    internal_token = agent_os._scheduler_token or agent_os._internal_service_token
    if internal_token is None:
        raise ValueError("internal_service_token must be set when scheduler is enabled")

    from agno.company.execution import _served_routine_endpoints
    from agno.company.routines import _AUTOMATION_CRON, _ensure_automation_schedule
    from agno.db.schemas.scheduler import PROACTIVE_SCHEDULE_ID
    from agno.os.manager.proactive import _ensure_proactive_schedule

    # Proactive Slack checks also depend on Goals but predate the Company owner tag.
    if not agent_os._goals_disabled:
        await _ensure_automation_schedule(
            agent_os.db,
            enabled=agent_os.company is not None,
            cron_expr=agent_os.company.cron if agent_os.company is not None else _AUTOMATION_CRON,
            preserve_cron=agent_os._implicit_goals,
        )
        await _ensure_proactive_schedule(agent_os)

    executor: ScheduleExecutor
    if agent_os.company is not None:
        from agno.company.routines import _CompanyScheduleExecutor

        executor = _CompanyScheduleExecutor(
            agent_os,
            app,
            company_db=agent_os._company_db,
            schedule_db=agent_os.db,
            base_url=base_url,
            internal_service_token=internal_token,
        )
    else:
        executor = ScheduleExecutor(base_url=base_url, internal_service_token=internal_token)
    poller = SchedulePoller(
        db=agent_os.db,
        executor=executor,
        poll_interval=agent_os._scheduler_poll_interval,
        exclude_managed_by="company" if agent_os._goals_disabled else None,
        exclude_schedule_id=PROACTIVE_SCHEDULE_ID if agent_os._goals_disabled else None,
        allowed_endpoints_by_owner=partial(_served_routine_endpoints, agent_os) if agent_os._implicit_goals else None,
    )

    app.state.scheduler_executor = executor
    app.state.scheduler_poller = poller
    await poller.start()

    yield

    await poller.stop()


# Default timeout (in seconds) when stopping the metrics calculation
_DEFAULT_METRICS_STOP_TIMEOUT = 30


@asynccontextmanager
async def metrics_lifespan(app: FastAPI, agent_os: "AgentOS"):
    """Calculate the metrics of every database with a lock row in the background: once at startup, then every
    metrics_calculation_interval_seconds. The lock row lets one process calculate at a time."""
    from itertools import chain

    # A database registered under several ids is calculated once
    dbs = list({id(db): db for db in chain.from_iterable(agent_os.dbs.values()) if has_metrics_lock_row(db)}.values())
    if not dbs:
        yield
        return

    # Calculated here, so a read never calculates them
    for db in dbs:
        stop_metrics_refresh_on_read(db)

    stopping = asyncio.Event()

    async def calculate_loop() -> None:
        """Main loop: calculate first, then sleep."""
        while not stopping.is_set():
            for db in dbs:
                try:
                    # Checked between days, so a shutdown releases the lock instead of holding it for its lease
                    if isinstance(db, AsyncBaseDb):
                        await get_metrics_calculation(db, should_stop=stopping.is_set)()
                    elif isinstance(db, BaseDb):
                        await asyncio.to_thread(get_metrics_calculation(db, should_stop=stopping.is_set))
                except Exception as exc:
                    log_error(f"Metrics calculation error: {database_error_message(exc)}")
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(stopping.wait(), timeout=agent_os.settings.metrics_calculation_interval_seconds)

    task = asyncio.create_task(calculate_loop())

    yield

    # A calculation in progress finishes before the database closes its connections
    stopping.set()
    try:
        await asyncio.wait_for(task, timeout=_DEFAULT_METRICS_STOP_TIMEOUT)
    except asyncio.TimeoutError as e:
        log_warning(f"Timed out waiting for the metrics calculation during shutdown: {e}")


def _combine_app_lifespans(lifespans: list, agent_os: "AgentOS") -> Any:
    """Combine multiple FastAPI app lifespan context managers into one."""

    @asynccontextmanager
    async def combined_lifespan(app):
        app.state._agno_startup_at = monotonic()
        # A custom lifespan can open pools before database startup, and resync can replace collections.
        collections = {id(k): k for k in agent_os._page_collections()}
        app.state._agno_page_collections = collections
        try:
            async with contextlib.AsyncExitStack() as stack:
                for lifespan in lifespans:
                    await stack.enter_async_context(lifespan(app))
                yield
        finally:
            del app.state._agno_page_collections
            for knowledge in collections.values():
                engine = getattr(knowledge, "_page_engine", None)
                if engine is not None:
                    try:
                        engine.dispose()
                    except Exception as exc:
                        log_warning(f"Failed to close knowledge storage for {knowledge.name!r}: {exc}")

    return combined_lifespan


def _fastapi_docs_routes(app: FastAPI) -> List[Route]:
    """Identify FastAPI's built-in docs without matching application handlers at the same paths."""
    paths = {
        "openapi": app.openapi_url,
        "swagger_ui_html": app.docs_url,
        "swagger_ui_redirect": app.swagger_ui_oauth2_redirect_url,
        "redoc_html": app.redoc_url,
    }
    return [route for route in app.routes if type(route) is Route and paths.get(route.name) == route.path]


def _get_disabled_feature_router(prefix: str, tag: str, requires: str) -> APIRouter:
    """Return a stub router that returns 503 for a feature that requires a missing dependency."""
    detail = f"{tag} not available: pass a `{requires}` to AgentOS to enable this feature."
    router = APIRouter(tags=[tag])
    feature = prefix.strip("/").replace("/", "_")

    # Register each method separately with a unique operation_id to avoid duplicates
    for method in ["GET", "POST", "PUT", "PATCH", "DELETE"]:

        @router.api_route(prefix, methods=[method], operation_id=f"disabled_{feature}_{method.lower()}")
        async def _disabled() -> None:
            raise HTTPException(status_code=503, detail=detail)

    # Catch-all sub-path route — hidden from schema
    @router.api_route(
        f"{prefix}/{{path:path}}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False
    )
    async def _disabled_subpath() -> None:
        raise HTTPException(status_code=503, detail=detail)

    return router


def _resolve_goals(
    goals: Optional[Union["GoalsConfig", List["Goal"], Literal[False]]],
    company: Optional["GoalsConfig"],
    config: Optional[AgentOSConfig],
    db: Optional[Union[BaseDb, AsyncBaseDb]],
    *,
    manager_enabled: bool,
) -> Optional["GoalsConfig"]:
    """Combine runtime resources and declarations without mutating the caller's configuration."""
    from dataclasses import replace

    from agno.goals import GoalsConfig

    settings = config.company if config else None
    declarations = config.goals if config else None
    legacy = goals is None and declarations is None
    if goals is not None and company is not None:
        raise ValueError("Pass either goals= or company= to AgentOS, not both")
    if goals is False:
        if settings is not None or declarations is not None:
            raise ValueError("goals=False conflicts with goals or company in config.yaml")
        return None

    # An empty declaration list must not opt a manager into exposing registry-only routes.
    if (
        manager_enabled
        and settings is None
        and company is None
        and not declarations
        and (goals is None or (isinstance(goals, list) and not goals))
    ):
        return None

    if isinstance(goals, list):
        company = GoalsConfig(goals=goals)
    elif isinstance(goals, GoalsConfig):
        company = goals
    elif goals is not None:
        raise TypeError("AgentOS.goals must be a list of Goal declarations, GoalsConfig, False or None")

    if settings is not None:
        if declarations is not None and settings.goals:
            raise ValueError("Declare Goals in either goals or company.goals in config.yaml")
        if declarations is None:
            declarations = settings.goals
    if declarations is not None:
        if company is None:
            company = GoalsConfig(goals=declarations)
        elif company.goals and declarations:
            raise ValueError("Declare Company Goals in code or config.yaml, not both")
        elif not company.goals:
            company = replace(company, goals=declarations)

    # Preserve legacy adapters that only implement part of the Company API.
    if company is not None and not legacy:
        storage = company.db if company.db is not None else db
        if storage is None or not _supports_goals(storage):
            raise ValueError("Goals need a supported database. Set AgentOS(db=...) or GoalsConfig(db=...).")
    return company


def _supports_goals(db: Union[BaseDb, AsyncBaseDb]) -> bool:
    """Check for an adapter implementation without connecting or provisioning tables."""
    if isinstance(db, AsyncBaseDb):
        return type(db).create_goal is not AsyncBaseDb.create_goal
    return isinstance(db, BaseDb) and type(db).create_goal is not BaseDb.create_goal


class AgentOS:
    def __init__(
        self,
        id: Optional[str] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        version: Optional[str] = None,
        db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
        checkpoint: Optional[Literal["runs", "tool-batch", "tools"]] = None,
        agents: Optional[List[Union[Agent, RemoteAgent, AgentProtocol, AgentFactory]]] = None,
        teams: Optional[List[Union[Team, RemoteTeam, TeamFactory]]] = None,
        workflows: Optional[List[Union[Workflow, RemoteWorkflow, WorkflowFactory]]] = None,
        knowledge: Optional[List[Knowledge]] = None,
        interfaces: Optional[List[BaseInterface]] = None,
        a2a_interface: bool = False,
        authorization: Union[bool, "Authorization"] = False,
        authorization_config: Optional[AuthorizationConfig] = None,
        user_isolation: bool = False,
        user_directory: Optional[Union[bool, "UserDirectory"]] = None,
        cors_allowed_origins: Optional[List[str]] = None,
        cors: Optional[CORSConfig] = None,
        media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
        config: Optional[Union[str, AgentOSConfig]] = None,
        settings: Optional[AgentOSSettings] = None,
        lifespan: Optional[Any] = None,
        mcp: Optional[Union[bool, MCPConfig]] = None,
        mcp_server: Optional[Union[bool, MCPConfig]] = None,
        mcp_auth: Optional["AuthProvider"] = None,
        base_app: Optional[FastAPI] = None,
        on_route_conflict: Literal["preserve_agentos", "preserve_base_app", "error"] = "preserve_agentos",
        tracing: bool = False,
        auto_provision_dbs: bool = True,
        run_hooks_in_background: bool = False,
        queue: Optional[QueueConfig] = None,
        event_stream: Optional[BaseEventStream] = None,
        telemetry: bool = True,
        registry: Optional[Registry] = None,
        scheduler: bool = False,
        scheduler_poll_interval: int = 15,
        scheduler_base_url: Optional[str] = None,
        internal_service_token: Optional[str] = None,
        public: Optional[Any] = None,
        manager: Optional[Union[bool, "OSManager"]] = None,
        company: Optional["GoalsConfig"] = None,
        filesystem: Optional[Union["FileSystem", List["FileSystem"]]] = None,
        *,
        goals: Optional[Union["GoalsConfig", List["Goal"], Literal[False]]] = None,
        api_docs: Optional[bool] = None,
        docs_enabled: Optional[bool] = None,
        evals: Optional[List[EvalSuite]] = None,
    ):
        """Initialize AgentOS.

        Args:
            id: Unique identifier for this AgentOS instance
            name: Name of the AgentOS instance
            description: Description of the AgentOS instance
            version: Version of the AgentOS instance
            db: Default database for the AgentOS instance. Agents, teams and workflows with no db will use this one.
            checkpoint: Default checkpoint level for agents in this AgentOS. Agents without their own
                checkpoint setting inherit this one. One of "runs", "tool-batch", "tools".
                None means no OS-level default; each agent falls
                back to "runs" at first-run time.
            agents: List of agents to include in the OS
            teams: List of teams to include in the OS
            workflows: List of workflows to include in the OS
            knowledge: Knowledge collections to register. Startup prepares page storage
                without fetching pages, refreshing content or generating embeddings.
            interfaces: List of interfaces to include in the OS
            manager: Enable Super Agent. Requires a synchronous db. Enables Goals by default
                on supported databases, including the Company routes and tools. Scheduling remains opt-in.
            goals: A list of Goal declarations or a GoalsConfig instance. Pass False to disable Goals.
            company: Earlier name for the Goals configuration. Use either company or goals.
            a2a_interface: Whether to expose the OS agents and teams in an A2A server
            config: Configuration file path or AgentOSConfig instance
            settings: AgentOSSettings for this instance. By default, AgentOS reads settings from the environment.
            api_docs: Serve Swagger UI at ``/docs``, ReDoc at ``/redoc`` and the schema at ``/openapi.json``.
                Overrides ``settings.api_docs_enabled``, which defaults to ``API_DOCS_ENABLED``, then ``DOCS_ENABLED``,
                then ``True``.
                Passing ``False`` also disables FastAPI's built-in docs on a supplied ``base_app`` and puts
                those paths behind authentication.
            docs_enabled: Deprecated alias for ``api_docs``. An explicit ``api_docs`` takes precedence.
            lifespan: Optional lifespan context manager for the FastAPI app
            mcp: Serve the OS over MCP (Model Context Protocol) at ``/mcp``. Pass
                ``True`` for the default surface (all default tools), or an
                ``MCPConfig`` to expose agents/teams/workflows as individual tools:
                its ``tools=[...]`` takes components, ``component.as_tool(name=...,
                description=...)`` markers, and custom callables. Default tools are
                off in ``MCPConfig`` unless ``default_tools=True``; ``include_tags``
                and ``exclude_tags`` scope those enabled default tools.
            mcp_server: Deprecated alias for ``mcp``, still accepted; passing both with
                different values is an error.
            mcp_auth: An ``AuthProvider`` object that owns authentication for the MCP
                endpoint (OAuth for connector clients like claude.ai and ChatGPT). Use
                ``AgentOSAuth.from_env()`` (from ``agno.os``) for people to sign in with
                their Agno account, ``AgentOSBuiltinAuth.from_env()`` for a connect secret
                and a typed email -- both bind to this AgentOS's Postgres db -- or an
                external provider such as WorkOS ``AuthKitProvider`` for bring-your-own.
                When set, fastmcp serves the provider's discovery/OAuth routes and the 401
                challenge on the MCP surface, agno bridges the verified identity into the
                tool layer, and the provider is composed with the service-account verifier
                and the existing JWT config so ``agno_pat_`` and agno-JWT bearers keep
                working. Requires the MCP server to be enabled via ``mcp``.
                When unset, the existing PAT/JWT path is unchanged.
            base_app: Optional base FastAPI app to use for the AgentOS. All routes and middleware will be added to this app.
            on_route_conflict: What to do when a route conflict is detected in case a custom base_app is provided.
            auto_provision_dbs: Whether to provision databases and prepare registered
                page-backed Knowledge collections at startup.
            authorization: The authorization setup. Prefer ``Authorization(...)`` -- one object for
                verification, roles, audit, and the admin API (see ``agno.os.authz.Authorization``).
                ``True`` verifies with ``authorization_config`` or the JWT_* environment variables.
                Either way a token's scopes decide, and when the OS database can hold roles
                (SQLite or Postgres) the role store and ``/authz`` are on beside them.
            authorization_config: Deprecated. Move its fields onto ``Authorization(...)`` and pass
                that as ``authorization=``. Still honoured with ``authorization=True`` so existing
                deployments keep booting; logs a warning once at construction.
            user_isolation: Opt in to per-user data isolation (each caller sees only their own
                sessions/memories). Enforced under authorization=True; advisory without auth.
            user_directory: A credential-less user directory (roster + disabled kill switch), a
                peer of authorization that works with or without it. ``True`` builds a UserDirectory
                from the OS db with auto-provision on; pass a ``UserDirectory`` (from
                ``agno.os.authz``) for control, such as ``UserDirectory(default_role=member)`` for
                the role a new user gets. Audit is not configured here: it lives on
                ``Authorization(audit=...)``, since a change trail without a verified identity has
                no actor to record.
            cors_allowed_origins: List of allowed CORS origins. Empty or None uses the settings defaults.
                Shorthand for ``cors=CORSConfig(origins=...)``; pass only one of the two.
            cors: Browser origin policy (``CORSConfig``): exact origins, a full-match origin
                regex, and whether to keep CORS origins already configured on ``base_app``.
            media_storage: Backend the media routes read stored media from. Defaults to the first
                one configured on an agent, team or workflow.
            tracing: If True, enables OpenTelemetry tracing for all agents and teams in the OS
            run_hooks_in_background: If True, run agent/team pre/post hooks as FastAPI background tasks (non-blocking)
            queue: Configuration for the AgentOS job queue (QueueConfig). Background runs
                execute through it today; it is not a message-broker integration.
                background=True runs are accepted immediately as PENDING and execute under
                queue.max_concurrency per replica (shared across agents, teams and workflows;
                enforced per event loop, so process-wide in the standard deployment). Runs beyond
                the cap wait in line and can still be cancelled while waiting. 0 or below disables
                capping. Setting queue.redis (URL or RedisCoordination) additionally enables
                BOTH cross-container transports for background runs, built from shared clients:
                distributed cancellation (control in) and the Redis event stream (events out), so
                cancel and /resume work from any replica. Process-global: last setter wins if
                multiple AgentOS instances configure it, and None leaves the current process
                settings untouched (concurrency falls back to the AGNO_BACKGROUND_MAX_CONCURRENCY
                env var or the default of 32).
            event_stream: Explicit event stream override (granular escape hatch). Takes
                precedence over the stream queue.redis would configure. Defaults to the
                in-memory stream when neither is set.
            telemetry: Whether to enable telemetry
            registry: Optional registry to use for the AgentOS
            scheduler: Whether to enable the cron scheduler
            scheduler_poll_interval: Seconds between scheduler poll cycles (default: 15)
            scheduler_base_url: Base URL for scheduler HTTP calls (default: http://127.0.0.1:7777)
            internal_service_token: Token for scheduler-to-OS auth (auto-generated if not provided)
            filesystem: A FileSystem, or a list of them, to include in the OS. Each one is listed in
                /config and browsable through the /filesystem routes whether or not an agent holds
                it. An agent gets file tools on one only by holding it.
            evals: List of eval suites to include in the OS
        """
        from agno.os.manager import OSManager

        if manager is not None and not isinstance(manager, (bool, OSManager)):
            raise TypeError("AgentOS.manager must be True, False, None, or OSManager")
        if manager:
            if db is None:
                raise ValueError("The manager needs AgentOS(db=...). Set a database for the manager.")
            if isinstance(db, AsyncBaseDb) or not isinstance(db, BaseDb):
                raise ValueError(
                    "The manager needs a synchronous OS database; the Studio tools write the component catalog"
                )

        self.config = load_yaml_config(config) if isinstance(config, str) else config
        company = _resolve_goals(goals, company, self.config, db, manager_enabled=bool(manager))
        if (
            not agents
            and not workflows
            and not teams
            and not knowledge
            and not filesystem
            and not db
            and company is None
        ):
            raise ValueError(
                "Either agents, teams, workflows, knowledge bases, a filesystem or a database must be provided."
            )

        self.agents: Optional[List[Union[Agent, RemoteAgent, AgentProtocol, AgentFactory]]] = agents
        self.teams: Optional[List[Union[Team, RemoteTeam, TeamFactory]]] = teams
        self.workflows: Optional[List[Union[Workflow, RemoteWorkflow, WorkflowFactory]]] = workflows
        self.a2a_interface = a2a_interface
        self.knowledge = knowledge
        self.evals = evals
        self._eval_suites: Optional[List[EvalSuite]] = None
        self.filesystems: List["FileSystem"] = self._normalize_filesystems(filesystem)
        self.settings = settings if settings is not None else AgentOSSettings()
        self._api_docs = api_docs if api_docs is not None else docs_enabled
        self.auto_provision_dbs = auto_provision_dbs
        self._app_set = False

        if base_app:
            self.base_app: Optional[FastAPI] = base_app
            self._app_set = True
            self.on_route_conflict = on_route_conflict
        else:
            self.base_app = None
            self._app_set = False
            self.on_route_conflict = on_route_conflict

        self.interfaces = interfaces or []

        self.name = name

        self._explicit_id = id
        self.id = id
        if not self.id:
            self.id = generate_id(self.name) if self.name else str(uuid4())

        self.version = version
        self.description = description
        self.db = db
        self.checkpoint = checkpoint

        self.telemetry = telemetry
        self.tracing = tracing

        self.public = public
        self.mcp_config: Optional[MCPConfig] = None
        # ``mcp_server`` is the deprecated alias for ``mcp``.
        if mcp is not None and mcp_server is not None and mcp != mcp_server:
            raise ValueError(
                "AgentOS() got both mcp= and its deprecated alias mcp_server= with different values; pass only mcp=."
            )
        self.mcp = mcp if mcp is not None else (mcp_server if mcp_server is not None else False)
        self.mcp_auth: Optional["AuthProvider"] = mcp_auth
        # Resolved lazily (and once): the MultiAuth-wrapped provider handed to FastMCP.
        self._resolved_mcp_auth: Optional["AuthProvider"] = None
        if self.mcp_auth is not None and not self.mcp:
            raise ValueError("AgentOS(mcp_auth=...) requires the MCP server: pass mcp=True or an MCPConfig.")
        self.lifespan = lifespan

        self.registry = registry
        # Knowledge mirrored into the registry by a sync (component-owned
        # instances collected for name resolution) is not a knowledge-route
        # source; anything else on the registry list the user put there -- at
        # construction or later via add_knowledge -- and feeds the routes on
        # every (re)sync. Provenance lives on the Registry itself (marked at
        # mirror time, never snapshotted), because a registry can be shared
        # between AgentOS instances: another OS's mirror must not look
        # user-registered here.

        # RBAC. Authentication (verify WHO the caller is) is separable from authorization (decide
        # what they may DO).
        #
        # The Authorization object (agno.os.authz.Authorization) owns token verification, managed
        # roles, audit, and the /authz admin API. Expand it here into the authorization_config the
        # pipeline below already understands, and record what it hands over: its role store
        # (provisioning + the /authz API), the provider it composed, the pinned issuer, and its
        # audit sink. It adopts this OS db so role definitions persist alongside agent data.
        self._authz_role_store: Any = None
        self._authz_provider: Any = None
        self._authz_issuer: Optional[str] = None
        self._auto_a2a_interface: Any = None

        # authorization= takes the switch or the object, never the low-level config: one spelling
        # for the deprecated type is enough, and it is the keyword that already exists.
        if isinstance(authorization, AuthorizationConfig):
            raise TypeError(
                "AgentOS(authorization=) takes True/False or an Authorization object. Pass an "
                "AuthorizationConfig as authorization_config= (deprecated), or move its fields onto "
                "Authorization(...) and pass that as authorization=."
            )
        if authorization_config is not None:
            log_warning(
                "AgentOS(authorization_config=...) is deprecated: move its fields onto "
                "Authorization(...) from agno.os.authz and pass it as AgentOS(authorization=...). "
                "The config still works with authorization=True for now."
            )

        from agno.os.authz.authorization import Authorization as _Authorization

        # The audit sink comes only from the Authorization object; a bare switch or no auth has none.
        audit: Optional["AuditSink"] = None
        if isinstance(authorization, _Authorization):
            # The object owns verification, so a config next to it would silently pick one and
            # drop the other. Fail loudly. The user directory is NOT owned by the object: it stays
            # a top-level AgentOS(user_directory=...) concern, a peer of user_isolation.
            if authorization_config is not None:
                raise ValueError(
                    "AgentOS(authorization=Authorization(...)) already owns authorization_config; "
                    "configure verification on the Authorization object, not on AgentOS."
                )
            authorization._wire(self.db)
            authorization_config = authorization.authorization_config()
            audit = authorization.audit_sink
            self._authz_role_store = authorization if authorization.uses_roles else None
            self._authz_provider = authorization.provider
            self._authz_issuer = authorization.issuer
            authorization = True
        elif authorization:
            # The bare switch gets the same role store and /authz API as the object, when the OS
            # database can hold roles. Verification stays with authorization_config and the JWT_*
            # environment variables. On any other database nothing is built and token scopes
            # decide alone.
            switch = _Authorization()._wire(self.db)
            if switch.uses_roles:
                self._authz_role_store = switch
                self._authz_provider = switch.provider

        self.authorization = authorization
        self.authorization_config = authorization_config
        # Per-user data isolation is a top-level opt-in (each caller sees only their own
        # sessions/memories). It ENFORCES under a verified identity (authorization=True); without
        # auth it is advisory -- the user_id is self-asserted, so it scopes a run's own writes but
        # is not a boundary. Kept as a peer of the directory: both key off identity, not roles.
        self.user_isolation = user_isolation

        self._goals_disabled = goals is False
        self._implicit_goals = False
        if manager and company is None and not self._goals_disabled:
            from agno.goals import GoalsConfig

            if db is None or not _supports_goals(db):
                self._goals_disabled = True
                log_warning(
                    "Goals disabled: the manager database does not support Goals. Pass goals=GoalsConfig(db=...) to use a separate database."
                )
            elif self._goals_namespace_in_use(db, manager if isinstance(manager, OSManager) else None):
                # Skip Company schedules on this worker just as for an explicit opt-out.
                self._goals_disabled = True
                log_warning(
                    "Goals disabled: the 'company' file namespace is already in use. "
                    "Move the notebook to another namespace or pass goals=GoalsConfig(db=...) with a separate database."
                )
            else:
                company = GoalsConfig()
                self._implicit_goals = True

        self.company = company
        self._company_db = (company.db if company.db is not None else db) if company is not None else None
        # Whether Company still has to start, because a database was not migrated yet.
        self._company_start_pending = False
        if company is not None and self._company_db is not None:
            from agno.company.filesystem import reserve_company_namespace, set_company_filesystem_bytes

            reserve_company_namespace(self._company_db)
            set_company_filesystem_bytes(self._company_db, company.max_filesystem_bytes)

        # One audit switch, on the Authorization object, for BOTH trails: the CHANGE log (who
        # edited roles/users -> authz_audit) and the DECISION log (every allow/deny ->
        # authz_decisions). It is an authorization concern because a trail is only accountability
        # under a verified identity; without one there is no actor to record. The sink is also
        # attached to the directory store below, so "audit on" means everything is logged. A sink
        # passed directly to a store of your own still wins there.
        self.audit: Optional["AuditSink"] = audit
        # The credential-less user directory is a PEER of authorization (who the users are +
        # the disabled kill-switch). ``user_directory=True`` is a shorthand: AgentOS builds the
        # UserDirectory on its own db, so callers avoid the manual wiring.
        self.user_directory = self._resolve_user_directory(user_directory)
        self._apply_default_role()
        # The /users directory API is served whenever a directory is configured. It is admin-gated
        # whenever an auth middleware runs (so callers have a verified identity to gate on) and
        # open only on a no-auth OS, where every route is open. See _admin_api_routers, which
        # passes auth_enabled so the gate knows which mode it is in.

        if cors is not None and cors_allowed_origins is not None:
            raise ValueError("Pass either cors=CORSConfig(origins=...) or cors_allowed_origins, not both.")
        self.cors = cors
        if cors is not None and cors.origins is not None:
            self.cors_allowed_origins = list(cors.origins)
        else:
            self.cors_allowed_origins = resolve_origins(cors_allowed_origins, self.settings.cors_origin_list)
        self._cors_origin_policy: Optional[OriginPolicy] = None
        self.media_storage = media_storage

        # If True, run agent/team hooks as FastAPI background tasks
        self.run_hooks_in_background = run_hooks_in_background

        # Queue configuration. None keeps the process defaults (env var or
        # library default for the concurrency cap, in-memory transports).
        # queue.redis wires the cross-container transports over the process
        # defaults only; the explicit event_stream parameter is applied first
        # and survives the wiring regardless of its type.
        self.queue = queue

        # Event stream FIRST: the coordination wiring below only replaces the
        # never-explicitly-set defaults and warns on asymmetric transports - it
        # must see the user's explicit stream, or the one split-Redis config it
        # exists to catch (custom stream on Redis A, wired cancellation on
        # Redis B) never warns.
        if event_stream is not None:
            set_event_stream(event_stream)

        if queue is not None:
            apply_queue_config(queue)

        from agno.os.authz._db import supports_service_accounts

        self._service_account_db = self.db
        if self.db is not None and self._authz_role_store is not None and not supports_service_accounts(self.db):
            self._service_account_db = self._authz_role_store._db

        # Scheduler configuration
        self._scheduler_enabled = scheduler
        self._scheduler_poll_interval = scheduler_poll_interval
        self._scheduler_base_url = scheduler_base_url
        # Super Agent starts background runs through the run routes, as the scheduler and Company do.
        shared_internal_token = internal_service_token is not None
        if (self._scheduler_enabled or company is not None or manager) and not internal_service_token:
            import secrets

            internal_service_token = secrets.token_urlsafe(32)
        self._internal_service_token = internal_service_token
        self._scheduler_token: Optional[str] = None
        self._scheduler_account = None
        if (
            (scheduler or shared_internal_token)
            and self._authz_role_store is not None
            and self._authz_role_store.roles_decide
            and internal_service_token
        ):
            import hmac

            self._scheduler_account = self._authz_role_store._configure_scheduler_account(provision=scheduler)
            # Shared across replicas configured with the same internal secret. A scheduler
            # credential authenticates only the scheduler, never the other internal callers.
            self._scheduler_token = hmac.digest(
                internal_service_token.encode(), f"agno:scheduler:v1:{self._scheduler_account.name}".encode(), "sha256"
            ).hex()

        # Shared verifier for service account tokens (agno_pat_...), created lazily
        # when a db is available. One instance per AgentOS so the failed-lookup
        # limiter and last_used_at throttle are shared across the REST and MCP apps.
        self._service_account_verifier: Optional[Any] = None

        # Client-side MCP: the MCPTools connections that agents/teams/workflows in this
        # AgentOS consume (collected so their lifecycles are managed in the app lifespan).
        # Unrelated to ``mcp=``, which SERVES this AgentOS as an MCP server at /mcp.
        self.mcp_tools: List[Any] = []
        self._mcp_app: Optional[Any] = None
        # Guards get_app() idempotency when a base_app is supplied (that path mutates
        # the caller's app in place, so preparing twice would double routes/lifespans).
        self._base_app_prepared: bool = False

        # Create the manager using this OS's registry and database, then initialize
        # it with the other components. Keep its members and tools out of the registry
        # so Studio cannot add them to new components.
        from agno.os.manager.manager import _build_manager

        self._manager_catalog_checked: Set[int] = set()
        self._mini_agent: Optional[Agent] = None
        self._mini_agent_unavailable_reason: Optional[str] = None
        # The Routine API's read and its PATCH handler, set when the Company routes are built.
        self._routine_api_read: Any = None
        self._routine_api_update: Any = None
        self._routine_api_resume: Any = None
        self._routine_api_live_runs: Any = None
        self._routine_api_pause: Any = None
        self._routine_api_trigger: Any = None
        self._routine_api_delete: Any = None
        self._schedule_api_disable: Any = None
        self._schedule_api_enable: Any = None
        self._schedule_api_delete: Any = None
        if self.company is not None:
            from agno.company.mini_agent import _build_mini_agent

            # Only explicit configuration opts registry-only components into HTTP routes.
            if not self._implicit_goals:
                from agno.company.execution import _mount_executors

                _mount_executors(self)

            # The Goals model, else Super Agent's when it is on, else the registry's first model.
            company_model = self.company.model
            if company_model is None and isinstance(manager, OSManager):
                company_model = manager.model
            if company_model is None and self.registry is not None and self.registry.models:
                company_model = self.registry.models[0]
            # Mini Agent runs under Super Agent's tool call limit: OSManager(tool_call_limit=...), or its default.
            limits = manager if isinstance(manager, OSManager) else OSManager()
            self._mini_agent = _build_mini_agent(self, company_model, tool_call_limit=limits.tool_call_limit)
            if self._mini_agent is None:
                self._mini_agent_unavailable_reason = (
                    "Mini Agent unavailable: configure GoalsConfig(model=...), OSManager(model=...) or Registry(models=[...])"
                    if company_model is None
                    else "Mini Agent unavailable: Company requires a database"
                )

        self._manager: Optional["_Manager"] = None
        self._manager_app: Optional[Any] = None
        self._knowledge_workflow: Optional[Workflow] = None
        self._schedule_app: Optional[FastAPI] = None
        if manager:
            manager_config = manager if isinstance(manager, OSManager) else OSManager()
            if self.registry is None:
                self.registry = Registry()
            self._manager = _build_manager(self, manager_config)
            self.agents = list(self.agents or [])
            self.teams = [*(self.teams or []), self._manager.team]

        if self._mini_agent is not None:
            if self.registry is None:
                self.registry = Registry()
            self.registry.exclude_components([self._mini_agent])
            self.registry._mini_agent = self._mini_agent
            # Served so the scheduler and the Task queue can reach it; listings leave it out.
            self.agents = [*(self.agents or []), self._mini_agent]
        self._apply_manager_manifest()

        self._initialize_agents()
        self._initialize_teams()
        self._initialize_workflows()

        # Populate registry with code-defined agents/teams
        self._populate_registry()
        self._warn_on_foreign_studio_registries()
        self._populate_registry_managers()

        # Discover knowledge instances and mirror them into the registry so that
        # GET /registry?resource_type=knowledge is consistent right after construction
        # (not only after get_app()/resync()).
        self._auto_discover_knowledge_instances()
        self._populate_registry_knowledge()

        # Collect models, tools, dbs and vector dbs from the agent/team/workflow tree
        self._bind_company_tools()
        self._populate_registry_components()

        # Track MCP tools declared on the registry so they connect in the same
        # lifespan as agent/team/workflow MCP tools (e.g. for components created
        # from registry tools via StudioTools)
        collect_mcp_tools_from_registry(self.registry, self.mcp_tools)

        # Check for duplicate IDs
        self._raise_if_duplicate_ids()
        self._drop_invalid_eval_suites()

        if self.tracing:
            self._setup_tracing()

    @property
    def goals(self) -> Optional["GoalsConfig"]:
        """The resolved Goals configuration, also available through the earlier company attribute."""
        return self.company

    @property
    def manager(self) -> Optional[Team]:
        """The OS Manager team, or None when disabled. Supports run() and arun()."""
        return self._manager.team if self._manager is not None else None

    def _owned_by_manager(self, component: Any) -> bool:
        """True for the manager's team and members, which never enter the registry."""
        return (getattr(component, "_registry_excluded", False) is True) or (
            self._manager is not None and self._manager.owns(component)
        )

    def _apply_manager_manifest(self) -> None:
        """Set default UI descriptions and prompts without replacing application settings."""
        from agno.os.config import AgentOSConfig
        from agno.registry._reserved import RESERVED_MEMBER_IDS

        defaults = self._manager.manifest() if self._manager is not None else {}
        if not defaults:
            return
        if self.config is None:
            self.config = AgentOSConfig()
        manifest = {key: value for key, value in (self.config.manifest or {}).items() if key not in RESERVED_MEMBER_IDS}
        for component_id, entry in defaults.items():
            manifest.setdefault(component_id, entry)
        self.config.manifest = manifest

    def run_diagnostics(
        self,
        *,
        required_env: Optional[Sequence[str]] = None,
        network_probe: bool = False,
        public_url: Optional[str] = None,
    ) -> "DiagnosticReport":
        """Run the model-free diagnostics: database, authorization, component ids, registry names,
        interfaces, scheduler, MCP and required environment variables. ``required_env`` defaults to the
        manager's configuration when a manager exists."""
        from agno.os.diagnostics import run_diagnostics

        return run_diagnostics(
            self, required_env=self._diagnostics_env(required_env), network_probe=network_probe, public_url=public_url
        )

    async def arun_diagnostics(
        self,
        *,
        required_env: Optional[Sequence[str]] = None,
        network_probe: bool = False,
        public_url: Optional[str] = None,
    ) -> "DiagnosticReport":
        """Async variant of run_diagnostics."""
        from agno.os.diagnostics import arun_diagnostics

        return await arun_diagnostics(
            self, required_env=self._diagnostics_env(required_env), network_probe=network_probe, public_url=public_url
        )

    def _diagnostics_env(self, required_env: Optional[Sequence[str]]) -> Sequence[str]:
        if required_env is not None:
            return required_env
        return self._manager.config.required_env if self._manager is not None else ()

    @property
    def mcp(self) -> bool:
        """Whether the MCP server is enabled. Assigning an ``MCPConfig`` enables
        the server and stores the config on ``mcp_config``, matching the constructor."""
        return self._mcp_enabled

    @mcp.setter
    def mcp(self, value: Union[bool, MCPConfig]) -> None:
        if isinstance(value, MCPConfig):
            self._mcp_enabled = True
            self.mcp_config = value
        else:
            import collections.abc

            # A dict here is always a mistake: bool(dict) would enable the server while
            # silently discarding every setting in it -- including authorize.
            if isinstance(value, collections.abc.Mapping):
                raise TypeError(
                    "AgentOS.mcp takes True/False or an MCPConfig instance; got a dict. "
                    "Pass MCPConfig(**your_dict) -- a plain dict would enable the server "
                    "but silently discard its settings, including authorize."
                )
            self._mcp_enabled = bool(value)

    @property
    def mcp_server(self) -> bool:
        """Deprecated alias for ``mcp``."""
        return self.mcp

    @mcp_server.setter
    def mcp_server(self, value: Union[bool, MCPConfig]) -> None:
        self.mcp = value

    def _add_agent_os_to_lifespan_function(self, lifespan):
        """
        Inspect a lifespan function and wrap it to pass agent_os if it accepts it.

        Returns:
            A wrapped lifespan that passes agent_os if the lifespan function expects it.
        """
        # Getting the actual function inside the lifespan
        lifespan_function = lifespan
        if hasattr(lifespan, "__wrapped__"):
            lifespan_function = lifespan.__wrapped__

        try:
            from inspect import signature

            # Inspecting the lifespan function signature to find its parameters
            sig = signature(lifespan_function)
            params = list(sig.parameters.keys())

            # If the lifespan function expects the 'agent_os' parameter, add it
            if "agent_os" in params:
                return partial(lifespan, agent_os=self)
            else:
                return lifespan

        except (ValueError, TypeError):
            return lifespan

    def resync(self, app: FastAPI) -> None:
        """Resync the AgentOS to discover, initialize and configure: agents, teams, workflows, databases and knowledge bases."""
        self._initialize_agents()
        self._initialize_teams()
        self._initialize_workflows()

        # Populate registry with code-defined agents/teams
        self._populate_registry()
        self._warn_on_foreign_studio_registries()
        self._populate_registry_managers()

        # Check for duplicate IDs
        self._raise_if_duplicate_ids()
        self._drop_invalid_eval_suites()
        app.state.eval_suites = self._eval_suites
        self._auto_discover_databases()
        self._auto_discover_media_storage()
        self._auto_discover_knowledge_instances()
        collections = getattr(app.state, "_agno_page_collections", None)
        if collections is not None:
            collections.update((id(k), k) for k in self._page_collections())
        self._populate_registry_knowledge()

        # Collect models, tools, dbs and vector dbs from the agent/team/workflow tree
        self._bind_company_tools()
        self._populate_registry_components()

        # Track MCP tools declared on the registry
        collect_mcp_tools_from_registry(self.registry, self.mcp_tools)

        # Reuse the already-started MCP app. Its BUILTIN tools close over this AgentOS
        # instance and resolve component ids at call time, so components added since
        # construction are runnable through them without a rebuild. EXPOSED tools
        # (MCPConfig.tools) are registered on the FastMCP server when the app is built:
        # an exposure added after boot appears in tools/list only after a restart --
        # and under default_tools=False it is unreachable over MCP until then (the
        # riding continue_run/cancel_run are bounded to the components published at
        # build time).
        # Building a fresh app here cannot fix that: it would mount one whose
        # StreamableHTTP lifespan never runs, so every /mcp request would 500.
        if self.mcp and self._mcp_app is None:
            try:
                from agno.os.mcp import get_mcp_server
            except ImportError as e:
                raise ImportError(
                    "`fastmcp` not installed. It is required for `mcp=True`. "
                    "Please install it using `pip install fastmcp`."
                ) from e

            self._mcp_app = get_mcp_server(self)

        self._reprovision_routers(app=app)

    def _mirror_authz_state_to_mcp_app(self, app: FastAPI) -> None:
        """Copy the authz state the MCP tool gate reads onto the mounted sub-app.

        The MCP tools are a mounted sub-app, so ``request.app`` inside the tool gate is
        that sub-app, not this AgentOS's app -- ``request.state`` crosses the mount
        boundary but ``request.app`` does not. Anything the gate resolves off
        ``app.state`` therefore has to be mirrored here, or it silently degrades: a
        missing provider drops managed-role/composite/FGA policy to scope-only, and a
        missing sink drops every MCP decision from the access trail.

        Kept next to the mount (and called from there as well as from seeding) so that
        ANY future rebuild or re-mount of ``_mcp_app`` re-applies it. Today the sub-app
        is built once, which is the only reason a seed-time-only mirror was correct --
        an implicit dependency worth not relying on.
        """
        if self._mcp_app is None or not hasattr(self._mcp_app, "state"):
            return
        parent = getattr(app, "state", None)
        if parent is None:
            return
        for attr in ("authorization_provider", "authz_audit"):
            value = getattr(parent, attr, None)
            if value is not None:
                setattr(self._mcp_app.state, attr, value)

    def _mount_mcp_app(self, app: FastAPI) -> None:
        """Mount the MCP app at root exactly once (idempotent across get_app/resync calls)."""
        if self._mcp_app is None:
            return
        # Re-apply on every mount, so a rebuilt sub-app can't silently lose the authz
        # state (on the first get_app() this is a no-op: seeding runs after the mount
        # and does the mirror itself).
        self._mirror_authz_state_to_mcp_app(app)
        if any(getattr(route, "app", None) is self._mcp_app for route in app.router.routes):
            return
        app.mount("/", self._mcp_app)
        setattr(app.routes[-1], "_agno_framework_route", True)

    def _reprovision_routers(self, app: FastAPI) -> None:
        """Re-provision all routes for the AgentOS."""
        # The home router is added by _add_built_in_routes below; adding it here too
        # would duplicate the GET / route on every resync.
        updated_routers = [
            get_session_router(dbs=self.dbs, media_storage=self.media_storage),
            get_media_router(dbs=self.dbs, media_storage=self.media_storage, settings=self.settings),
            get_memory_router(dbs=self.dbs),
            get_learnings_router(dbs=self.dbs, settings=self.settings),
            get_eval_router(
                dbs=self.dbs,
                agents=self._agents or None,  # type: ignore[arg-type]
                teams=self._teams or None,  # type: ignore[arg-type]
                settings=self.settings,
                eval_suites=self._eval_suites,
            ),
            get_metrics_router(
                dbs=self.dbs,
                settings=self.settings,
                role_store=self._authz_role_store,
                auth_enabled=self._auth_configured(),
            ),
            get_knowledge_router(knowledge_instances=self.knowledge_instances, settings=self.settings, agent_os=self),
            get_traces_router(dbs=self.dbs),
            get_database_router(self, settings=self.settings),
            get_filesystem_router(self, settings=self.settings),
        ]
        if self.company is not None:
            from agno.os.routers.company.details import get_company_details_router
            from agno.os.routers.company.files import get_company_files_router
            from agno.os.routers.company.goals import get_goals_router
            from agno.os.routers.company.heartbeat import get_heartbeat_router
            from agno.os.routers.company.playbook import get_playbook_router
            from agno.os.routers.company.projects import get_projects_router
            from agno.os.routers.company.runs import get_company_runs_router
            from agno.os.routers.company.tasks import get_tasks_router

            updated_routers.append(get_company_details_router(self))
            updated_routers.append(get_goals_router(db=self._company_db, settings=self.settings, schedule_db=self.db))
            updated_routers.append(get_heartbeat_router(self))
            updated_routers.append(get_projects_router(db=self._company_db, settings=self.settings))
            updated_routers.append(
                get_tasks_router(db=self._company_db, settings=self.settings, registry=self.registry, agent_os=self)
            )
            updated_routers.append(
                get_playbook_router(db=self._company_db, settings=self.settings, config=self.company)
            )
            updated_routers.append(get_company_runs_router(self))
            updated_routers.append(get_company_files_router(self))
        # Routes that require a database
        if self.db is not None:
            if isinstance(self.db, BaseDb):
                updated_routers.append(get_components_router(os_db=self.db, registry=self.registry))
            else:
                updated_routers.append(_get_disabled_feature_router("/components", "Components", "sync db (BaseDb)"))
            updated_routers.append(
                get_schedule_router(
                    os_db=self.db,
                    settings=self.settings,
                    include_agents=self.agents,
                    include_teams=self.teams,
                    include_workflows=self.workflows,
                    agent_os=self,
                )
            )
            updated_routers.append(get_approval_router(os_db=self.db, settings=self.settings))
            updated_routers.append(get_service_accounts_router(os_db=self._service_account_db, settings=self.settings))
            updated_routers.extend(self._admin_api_routers())
        else:
            for prefix, tag in [
                ("/components", "Components"),
                ("/schedules", "Schedules"),
                ("/approvals", "Approvals"),
                ("/service-accounts", "Service Accounts"),
            ]:
                updated_routers.append(_get_disabled_feature_router(prefix, tag, "db"))
        # Registry router
        if self.registry is not None:
            updated_routers.append(get_registry_router(registry=self.registry))
        else:
            updated_routers.append(_get_disabled_feature_router("/registry", "Registry", "registry"))

        # Clear all previously existing routes
        app.router.routes = [
            route
            for route in app.router.routes
            if hasattr(route, "path")
            and (
                route.path in ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"]
                or route.path.startswith("/mcp")
            )
        ]

        # Add the built-in routes
        self._add_built_in_routes(app=app)

        # Add the updated routes
        for router in updated_routers:
            self._add_router(app, router)

        # Mount MCP if needed
        if self.mcp:
            self._mount_mcp_app(app)

    def _add_built_in_routes(self, app: FastAPI) -> None:
        """Add all AgentOS built-in routes to the given app."""
        # Always add the home router: explicit routes win over the root MCP Mount, and
        # without it GET / falls through to the MCP app's plain-text 404.
        self._add_router(app, get_home_router(self))

        self._add_router(app, get_health_router(health_endpoint="/health"))
        self._add_router(app, get_info_router(self))
        self._add_router(app, get_base_router(self, settings=self.settings))
        self._add_router(app, get_agent_router(self, settings=self.settings, registry=self.registry))
        self._add_router(app, get_team_router(self, settings=self.settings, registry=self.registry))
        self._add_router(app, get_workflow_router(self, settings=self.settings))
        self._add_router(app, get_websocket_router(self, settings=self.settings))

        # Job queue operations surface (DLQ, requeue, stats) - only meaningful
        # when the durable queue is enabled
        if self.queue is not None and self.queue.durable:
            self._add_router(app, get_queue_router(self, settings=self.settings))
        else:
            # Parity with every other switchable feature: answer 503 naming
            # the switch instead of 404ing the whole surface
            self._add_router(app, _get_disabled_feature_router("/queue", "Queue", "queue=QueueConfig(durable=True)"))

        # Add A2A interface if relevant
        has_a2a_interface = False
        self._public_interface_routes: List[tuple[str, str]] = []

        # Interfaces sharing a bot token and the settings that decide whose Task it is deliver the same results,
        # so only the first posts them, also when get_app runs again
        def delivery_key(interface: BaseInterface) -> Tuple[str, Optional[FrozenSet[Tuple[str, str]]], bool, bool]:
            users = interface.ctx.users  # type: ignore[attr-defined]
            return (
                interface.ctx.token,  # type: ignore[attr-defined]
                None if users is None else frozenset(users.items()),
                interface.ctx.resolve_user_identity,  # type: ignore[attr-defined]
                interface.ctx.authorize_senders,  # type: ignore[attr-defined]
            )

        delivery_owners = {
            delivery_key(interface): getattr(interface, "company")
            for interface in self.interfaces
            if getattr(getattr(interface, "company", None), "deliver", False)
        }
        for interface in self.interfaces:
            if interface.__class__.__name__ == "A2A":
                has_a2a_interface = True
                # The interface AgentOS created serves every entity, including the ones added since
                if interface is self._auto_a2a_interface:
                    interface.agents = self._get_a2a_agents()  # type: ignore[attr-defined]
                    interface.teams = self._teams or None  # type: ignore[attr-defined]
                    interface.workflows = self._workflows or None  # type: ignore[attr-defined]
                # Agent Cards declare how to authenticate when the OS requires a bearer token
                if getattr(interface, "security_schemes", None) is None:
                    interface.security_schemes = self._get_a2a_security_schemes()  # type: ignore[attr-defined]
            if interface.type == "slack" and interface.team is not None and interface.team is self.manager:
                # Slack serving the Manager team reaches Company through the AgentOS that owns it
                if getattr(interface, "company", None) is None:
                    from agno.os.interfaces.slack.company import CompanyBridge

                    key = delivery_key(interface)
                    bridge = CompanyBridge(self, delivery_owner=delivery_owners.get(key))
                    interface.company = bridge  # type: ignore[attr-defined]
                    delivery_owners.setdefault(key, bridge)
            interface_router = interface.get_router()
            if getattr(interface, "authenticates_own_requests", False):
                self._public_interface_routes.extend(
                    (method, route.path)
                    for route in interface_router.routes
                    if hasattr(route, "methods") and hasattr(route, "path")
                    for method in route.methods
                )
            self._add_router(app, interface_router)
        if self.a2a_interface and not has_a2a_interface:
            from agno.os.interfaces.a2a import A2A

            a2a_interface = A2A(
                agents=self._get_a2a_agents(),  # type: ignore[arg-type]
                teams=self._teams or None,  # type: ignore[arg-type]
                workflows=self._workflows or None,  # type: ignore[arg-type]
                security_schemes=self._get_a2a_security_schemes(),
            )
            self._auto_a2a_interface = a2a_interface
            self.interfaces.append(a2a_interface)
            self._add_router(app, a2a_interface.get_router())

    def _get_a2a_agents(self) -> Optional[List[Any]]:
        """The agents the A2A interface serves: external agents (Claude, Codex, ...) next to the local agents."""
        a2a_agents = [a for a in _listed(self.agents) if isinstance(a, (Agent, BaseExternalAgent))]
        return a2a_agents or None

    def _get_a2a_security_schemes(self) -> Optional[Dict[str, Any]]:
        """The security schemes A2A Agent Cards declare: bearer when the OS requires a token, else none."""
        security_key = self.settings.os_security_key if self.settings else None
        if not self.authorization and not security_key:
            return None
        from agno.os.interfaces.a2a.agent_card import build_bearer_security_schemes

        # JWTs when authorization is on; the security key is an opaque token
        return build_bearer_security_schemes(bearer_format="JWT" if self.authorization else None)

    def _raise_if_duplicate_ids(self) -> None:
        """Check for duplicate IDs within each entity type.

        Raises:
            ValueError: If duplicate IDs are found within the same entity type
        """
        from agno.os.manager.manager import _raise_if_reserved_ids

        _raise_if_reserved_ids(
            [*(self.agents or []), *(self.teams or []), *(self.workflows or [])],
            owned=[
                *(self._manager.components if self._manager is not None else []),
                *([self._mini_agent] if self._mini_agent is not None else []),
            ],
        )
        duplicate_ids: List[str] = []

        for entities in [self.agents, self.teams, self.workflows]:
            if not entities:
                continue
            seen_ids: set[str] = set()
            for entity in entities:
                entity_id = entity.id
                if entity_id is None:
                    continue
                if entity_id in seen_ids:
                    if entity_id not in duplicate_ids:
                        duplicate_ids.append(entity_id)
                else:
                    seen_ids.add(entity_id)

        if duplicate_ids:
            raise ValueError(f"Duplicate IDs found in AgentOS: {', '.join(repr(id_) for id_ in duplicate_ids)}")

    def _drop_invalid_eval_suites(self) -> None:
        """Keep only the eval suites this OS can serve: a unique id, at least one case, and every case
        running the same local agent or team registered on this OS.

        Any other suite is dropped with a warning instead of raising: an eval suite is optional, so a
        misconfigured one must never stop the OS.
        """
        agents = self._agents
        teams = self._teams
        registered: List[EvalSuite] = []
        seen_ids: set[str] = set()
        for eval_suite in self.evals or []:
            if not isinstance(eval_suite, EvalSuite):
                log_warning(
                    f"{type(eval_suite).__name__} is not served: AgentOS requires an EvalSuite targeting a registered agent or team."
                )
                continue
            if not eval_suite.id or not eval_suite.cases:
                log_warning(f"Eval suite '{eval_suite.id}' is not served: it needs an id and at least one case.")
                continue
            if eval_suite.id in seen_ids:
                log_warning(f"Eval suite '{eval_suite.id}' is not served: another eval suite already uses this id.")
                continue
            try:
                cases = eval_suite._resolve()
                for case in cases:
                    case._validate_ready()
            except (TypeError, ValueError) as exc:
                log_warning(f"Eval suite '{eval_suite.id}' is not served: {exc}")
                continue
            unregistered = [
                case
                for case in cases
                if (case.agent is not None and not any(case.agent is agent for agent in agents))
                or (case.team is not None and not any(case.team is team for team in teams))
            ]
            if unregistered:
                log_warning(
                    f"Eval suite '{eval_suite.id}' is not served: case '{unregistered[0].name}' runs an agent or "
                    "team that is not registered on this AgentOS. Pass the same object in agents= or teams=."
                )
                continue
            # One target per suite, as every eval stamps exactly one agent or team.
            if len({id(case.agent if case.agent is not None else case.team) for case in cases}) > 1:
                log_warning(
                    f"Eval suite '{eval_suite.id}' is not served: its cases run more than one agent or team. "
                    "Split it into one suite per agent or team."
                )
                continue
            seen_ids.add(eval_suite.id)
            registered.append(eval_suite)
        self._eval_suites = registered or None

    @property
    def _agents(self) -> List[Agent]:
        """Local agents only — excludes RemoteAgent and AgentFactory."""
        return [a for a in (self.agents or []) if isinstance(a, Agent)]

    @property
    def _teams(self) -> List[Team]:
        """Local teams only — excludes RemoteTeam and TeamFactory."""
        return [t for t in (self.teams or []) if isinstance(t, Team)]

    @property
    def _workflows(self) -> List[Workflow]:
        """Local workflows only — excludes RemoteWorkflow and WorkflowFactory."""
        return [w for w in (self.workflows or []) if isinstance(w, Workflow)]

    def _make_app(self, lifespan: Optional[Any] = None) -> FastAPI:
        app_kwargs: Dict[str, Any] = {}
        # FastAPI 0.142.0+ traces every request once a global tracer provider exists, which
        # tracing=True installs. Opt out so only Agno runs produce spans, unless the
        # provider is the application's own: then Agno stores nothing and its request
        # spans belong to the application's backend.
        if self.tracing and _FASTAPI_SUPPORTS_TELEMETRY and _agno_tracing_is_active():
            app_kwargs["telemetry"] = {"tracing": False}
        return FastAPI(
            title=self.name or "Agno AgentOS",
            version=self.version or "1.0.0",
            description=self.description or "Your multi-agent operating system.",
            docs_url="/docs" if self.settings.api_docs_enabled else None,
            redoc_url="/redoc" if self.settings.api_docs_enabled else None,
            openapi_url="/openapi.json" if self.settings.api_docs_enabled else None,
            lifespan=lifespan,
            **app_kwargs,
        )

    async def _acheck_sandbox_tables(self) -> None:
        """Fail startup, with the remedy, when a sandboxed agent's bindings table is from another build.

        Tables are created here only when the OS provisions databases; otherwise an existing
        table is validated and a missing one is left to the deployment, as the first run was.
        """
        for entry in self._sandboxed_agents():
            from agno.sandbox import _harness

            await _harness.acheck_tables(entry, create=self.auto_provision_dbs)

    async def _alog_repository_access(self) -> None:
        """Log, once, whether each sandboxed agent's GitHub token is accepted and can clone and push to the
        repositories the agent has ready. Nothing fails because of the answer."""
        try:
            agents = self._sandboxed_agents()
            if agents:
                from agno.sandbox.repository import alog_access

                await alog_access(agents)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            # A report only: its failure is logged, never left as an unretrieved task exception.
            log_warning(f"Could not report what the sandboxes' GitHub tokens reach: {error}")

    @staticmethod
    def _nearest_postgres(db: Any, inherited_db: Any) -> Any:
        """``db`` when it is Postgres, which a sandbox coordinates on, otherwise the enclosing one."""
        from agno.db.postgres import AsyncPostgresDb, PostgresDb

        return db if isinstance(db, (PostgresDb, AsyncPostgresDb)) else inherited_db

    def _collect_sandboxed_team_members(self, team: Any, inherited_db: Any, found: List[Any], seen: set) -> None:
        """Add (member, database) for a team's sandboxed harness members, at any depth, to ``found``.

        A member list built by a factory is not walked. The database is the nearest Postgres one among
        the member's enclosing teams, then ``inherited_db``.
        """
        if id(team) in seen or not isinstance(getattr(team, "members", None), list):
            return
        seen.add(id(team))
        team_db = self._nearest_postgres(getattr(team, "db", None), inherited_db)
        for member in team.members:
            if isinstance(member, BaseExternalAgent) and member.sandbox is not None:
                found.append((member, team_db))
            elif isinstance(member, Team):
                self._collect_sandboxed_team_members(member, team_db, found, seen)

    def _sandboxed_team_members(self) -> List[Any]:
        """(member, database) for sandboxed harness agents that are members of a served team, at any depth.

        They run their turns through the same coordinator as a served sandboxed agent, so they get the
        same startup checks. The database is the nearest Postgres one among the member's enclosing
        teams, None when none of them has one.
        """
        found: List[Any] = []
        seen: set = set()
        for team in self._teams or []:
            self._collect_sandboxed_team_members(team, None, found, seen)
        return found

    def _sandboxed_workflow_agents(self) -> List[Any]:
        """(agent, database) for sandboxed harness agents inside a served workflow, at any depth.

        That covers harness agents used as steps and members of a team used as a step, which run their
        turns through the same coordinator as a served sandboxed agent; steps built by a callable are not
        walked. The database is the nearest Postgres one among the agent's enclosing teams and
        workflows, None when none of them has one.
        """
        from agno.workflow.condition import Condition
        from agno.workflow.loop import Loop
        from agno.workflow.parallel import Parallel
        from agno.workflow.router import Router
        from agno.workflow.step import Step
        from agno.workflow.steps import Steps
        from agno.workflow.workflow import Workflow

        found: List[Any] = []
        seen: set = set()

        def visit(item: Any, inherited_db: Any) -> None:
            if isinstance(item, BaseExternalAgent):
                if item.sandbox is not None:
                    found.append((item, inherited_db))
            elif isinstance(item, Team):
                self._collect_sandboxed_team_members(item, inherited_db, found, seen)
            elif isinstance(item, Workflow):
                visit_workflow(item, inherited_db)
            elif isinstance(item, list):
                # Router choices, for one, may hold a list of steps, which the router runs as Steps.
                for child in item:
                    visit(child, inherited_db)
            elif isinstance(item, (Step, Steps, Loop, Parallel, Condition, Router)):
                for attr in ("agent", "team", "workflow"):
                    if getattr(item, attr, None) is not None:
                        visit(getattr(item, attr), inherited_db)
                for attr in ("steps", "else_steps", "choices"):
                    children = getattr(item, attr, None)
                    if isinstance(children, list):
                        visit(children, inherited_db)

        def visit_workflow(workflow: Any, inherited_db: Any) -> None:
            if id(workflow) in seen or not isinstance(getattr(workflow, "steps", None), list):
                return
            seen.add(id(workflow))
            workflow_db = self._nearest_postgres(getattr(workflow, "db", None), inherited_db)
            visit(workflow.steps, workflow_db)

        for workflow in self._workflows or []:
            visit_workflow(workflow, None)
        return found

    def _sandboxed_agents(self) -> List[Any]:
        """Every sandboxed harness agent with a database: served, a team member or inside a workflow."""
        nested = [*self._sandboxed_team_members(), *self._sandboxed_workflow_agents()]
        return [
            entry
            for entry in [*(self.agents or []), *(agent for agent, _ in nested)]
            if isinstance(entry, BaseExternalAgent) and entry.sandbox is not None and entry.db is not None
        ]

    def _prepare_sandboxed_agent(self, agent: BaseExternalAgent, fallback_db: Any) -> None:
        """Give a sandboxed agent a database and fail at startup on what would fail its first turn.

        Used for served agents, team members and agents inside workflows alike. An agent without its
        own database gets ``fallback_db``, then the OS's."""
        from agno.sandbox import _harness

        if agent.db is None:
            agent.db = fallback_db or self.db
        # Fail at startup, not on the first run, when the sandbox has no Postgres to coordinate on.
        _harness._check_db(agent)
        if self.queue is not None and self.queue.durable:
            _harness.check_queue_checkpoints(agent)

    @staticmethod
    def _normalize_filesystems(filesystem: Any) -> List["FileSystem"]:
        """The filesystems declared on the OS, as a list."""
        if filesystem is None:
            return []
        from agno.fs import FileSystem

        stores = list(filesystem) if isinstance(filesystem, (list, tuple)) else [filesystem]
        for store in stores:
            if not isinstance(store, FileSystem):
                raise TypeError("AgentOS filesystem must be a FileSystem or a list of FileSystem instances")
        return stores

    def _user_isolation_enabled(self) -> bool:
        """The top-level flag, or the legacy AuthorizationConfig(user_isolation=True) on an authorized OS."""
        return bool(
            self.user_isolation
            or (
                self.authorization
                and self.authorization_config is not None
                and self.authorization_config.user_isolation
            )
        )

    def _goals_namespace_in_use(self, db: Union[BaseDb, AsyncBaseDb], manager: Optional["OSManager"]) -> bool:
        """Do not take over an application store when enabling Goals by default."""
        from agno.company.filesystem import COMPANY_NAMESPACE, _has_unclaimed_company_files, company_filesystem
        from agno.fs import FileSystem
        from agno.fs.toolkit import FileSystemTools
        from agno.os.routers.filesystem.utils import _filesystem_key

        try:
            store = company_filesystem(db)
        except NotImplementedError:
            return False

        def application_stores() -> Iterator[FileSystem]:
            # File browsing groups stores by backend and namespace, even for a
            # user-scoped declaration. A Company store would hide the private one.
            yield from self.filesystems
            if manager and manager.notes and not manager.notes.user_scoped:
                yield manager.notes
            for owner in (manager, self.registry, *self._iter_component_carriers()):
                declared = getattr(owner, "filesystem", None)
                stores = list(declared) if isinstance(declared, list) else [declared]
                tools = getattr(owner, "tools", None)
                if isinstance(tools, list):
                    stores.extend(tool.fs for tool in tools if isinstance(tool, FileSystemTools))
                # Agent initialization assigns this same ID later, after namespace reservation.
                component_id = None
                if isinstance(owner, (Agent, Team)):
                    component_id = owner.id
                    if component_id is None and owner.name:
                        component_id = generate_id_from_name(owner.name)
                agent_id = component_id if isinstance(owner, Agent) else None
                team_id = component_id if isinstance(owner, Team) else None
                for fs in stores:
                    if fs is True and agent_id == COMPANY_NAMESPACE:
                        yield FileSystem(owner.db or db, namespace=agent_id)
                    elif isinstance(fs, FileSystem):
                        if component_id == COMPANY_NAMESPACE:
                            fs = fs.resolve(agent_id=agent_id, team_id=team_id)
                        yield fs

        key = _filesystem_key(store)
        return any(
            fs.namespace == COMPANY_NAMESPACE and _filesystem_key(fs) == key for fs in application_stores()
        ) or _has_unclaimed_company_files(db, store)

    def _company_filesystem(self) -> Optional["FileSystem"]:
        """The Company filesystem, when Company is on and its database can hold files."""
        if self._company_db is None:
            return None
        from agno.company.filesystem import company_filesystem

        try:
            return company_filesystem(self._company_db, config=self.company)
        except NotImplementedError:
            return None

    def _served_filesystems(self) -> List["FileSystem"]:
        """The declared filesystems as this AgentOS serves them.

        One that left ``user_scoped`` unset takes the ``user_isolation`` setting of this AgentOS.
        The value is set on a copy, so the declared FileSystem is not changed and one declared on
        two AgentOS instances follows each. One that set ``user_scoped``, True or False, keeps it.
        """
        from copy import copy

        user_isolation = self._user_isolation_enabled()
        served: List["FileSystem"] = []
        for filesystem in self.filesystems:
            if filesystem.user_scoped is None:
                filesystem = copy(filesystem)
                filesystem.user_scoped = user_isolation
            served.append(filesystem)
        return served

    def _initialize_agents(self) -> None:
        """Initialize and configure all agents for AgentOS usage."""
        # Inject db into external framework agents (not covered by self._agents)
        for entry in self.agents or []:
            if isinstance(entry, BaseExternalAgent):
                if self.db is not None and entry.db is None:
                    entry.db = self.db
                entry.store_events = True
                if entry.sandbox is not None:
                    self._prepare_sandboxed_agent(entry, self.db)

        # Manager specialists need normal initialization, but are not served agents.
        agents_to_initialize = [*self._agents, *([self._manager.builder] if self._manager else [])]
        if not agents_to_initialize:
            return

        from agno.agent import _init as agent_init

        # Same rule the auth middleware applies.
        user_isolation = self._user_isolation_enabled()
        for agent in agents_to_initialize:
            # Set the default db to agents without their own
            if self.db is not None and agent.db is None:
                agent.db = self.db
            if agent.filesystem or agent.tools:
                agent_init.apply_filesystem_user_isolation(agent, user_isolation)
            # Set the default checkpoint level on agents without their own
            if self.checkpoint is not None and agent.checkpoint is None:
                agent.checkpoint = self.checkpoint
            # Track all MCP tools to later handle their connection
            if agent.tools and isinstance(agent.tools, list):
                for tool in agent.tools:
                    # Checking if the tool is an instance of MCPTools or a subclass of it
                    if hasattr(type(tool), "__mro__"):
                        mro_names = {cls.__name__ for cls in type(tool).__mro__}
                        if "MCPTools" in mro_names:
                            if tool not in self.mcp_tools:
                                self.mcp_tools.append(tool)

            agent.initialize_agent()

            # Required for the built-in routes to work
            agent.store_events = True

            # Propagate run_hooks_in_background setting from AgentOS to agents
            agent._run_hooks_in_background = self.run_hooks_in_background

    def _initialize_teams(self) -> None:
        """Initialize and configure all teams for AgentOS usage."""
        if not self._teams:
            return

        # Sandboxed harness members coordinate their computers on Postgres, as served sandboxed agents do.
        for member, team_db in self._sandboxed_team_members():
            self._prepare_sandboxed_agent(member, team_db)

        for team in self._teams:
            # Set the default db to teams without their own
            if self.db is not None and team.db is None:
                team.db = self.db

            # Track all MCP tools recursively
            collect_mcp_tools_from_team(team, self.mcp_tools)

            team.initialize_team()

            if isinstance(team.members, list):
                for member in team.members:
                    if isinstance(member, Agent):
                        member.team_id = None
                        member.initialize_agent()
                    elif isinstance(member, Team):
                        member.initialize_team()

            # Required for the built-in routes to work
            team.store_events = True

            # Propagate run_hooks_in_background setting to team and all nested members
            team.propagate_run_hooks_in_background(self.run_hooks_in_background)

    def _initialize_workflows(self) -> None:
        """Initialize and configure all workflows for AgentOS usage."""
        # Applications can replace the entire workflow list before resync.
        if self._manager is not None and self._manager.config.manage_knowledge:
            from agno.db.base import ComponentType
            from agno.os.manager.knowledge import knowledge_workflow

            operation = self._knowledge_workflow or knowledge_workflow(self)
            assert self.registry is not None
            if any(w.id == operation.id for w in self.registry.workflows):
                raise ValueError("manage-knowledge workflow ID already in use")
            workflows = self.workflows or []
            if any(w.id == operation.id and w is not operation for w in workflows):
                raise ValueError("manage-knowledge workflow ID already in use")
            if not any(w is operation for w in workflows):
                # Code workflows take precedence over Studio workflows with the same ID.
                assert isinstance(self.db, BaseDb) and operation.id is not None
                try:
                    stored = self.db.get_component(
                        operation.id, component_type=ComponentType.WORKFLOW, include_deleted=True
                    )
                except NotImplementedError:
                    stored = None
                if stored is not None:
                    raise ValueError(
                        "manage-knowledge workflow ID already in use by a stored workflow. "
                        "Migrate it to a different ID before enabling knowledge management."
                    )
                self._knowledge_workflow = operation
                self.workflows = [*workflows, operation]
            self.registry.exclude_components([operation])
        elif self._knowledge_workflow is not None:
            self.workflows = [w for w in self.workflows or [] if w is not self._knowledge_workflow]
        if not self._workflows:
            return

        for workflow in self._workflows:
            # Set the default db to workflows without their own
            if self.db is not None and workflow.db is None:
                workflow.db = self.db

        # Sandboxed agents inside workflows, such as members of a team used as a step, get the same
        # startup checks as served sandboxed agents and team members.
        for agent, owner_db in self._sandboxed_workflow_agents():
            self._prepare_sandboxed_agent(agent, owner_db)

        for workflow in self._workflows:
            # Track MCP tools recursively in workflow members
            collect_mcp_tools_from_workflow(workflow, self.mcp_tools)

            if not workflow.id:
                workflow.id = generate_id_from_name(workflow.name)

            # Required for the built-in routes to work
            workflow.store_events = True

            # Propagate run_hooks_in_background setting to workflow and all its step agents/teams
            workflow.propagate_run_hooks_in_background(self.run_hooks_in_background)

    def _populate_registry(self) -> None:
        """Populate the registry with code-defined agents, teams, and workflows.

        This ensures that components loaded from DB can rehydrate their
        references using code-defined components via the registry, and that
        Studio surfaces holding this registry can see everything the OS
        serves.
        """
        if self.registry is None:
            self.registry = Registry()
        from agno.os.manager.manager import _raise_if_reserved_ids

        # Check before filtering mirrors, including nested application members and
        # registry entries appended since construction. Framework copies stay excluded.
        _raise_if_reserved_ids(
            [
                component
                for component in [
                    *self._iter_component_carriers(),
                    *self.registry.agents,
                    *self.registry.teams,
                    *self.registry.workflows,
                ]
                if not getattr(component, "_registry_excluded", False)
            ]
        )
        if self._manager is not None:
            self.registry.exclude_components(self._manager.components)

        # Name the db behind the component catalog outright, including when
        # there is none. A Studio toolkit given no db of its own resolves this
        # rather than guessing at the head of registry.dbs: that list is
        # whatever the component tree happened to carry, so guessing binds
        # Studio to an agent-private session db and writes the catalog where no
        # OS surface reads it.
        if self.db is not None:
            # This OS's db backs the catalog. Declared again on every run so a
            # resync, or a db swapped in place, reaches Studio too.
            #
            # A db that cannot back a synchronous catalog still gets to be the
            # one declared: declare_component_db reads it as a refusal, and a
            # refusal is the honest answer. Reaching for the registry's list
            # instead whenever this db is async or remote would put the guess
            # back exactly where this declaration removed it, and would land
            # the catalog behind the listings an OS turns off for such a db:
            # /components, and the stored half of /agents, /teams and
            # /workflows.
            self.registry.declare_component_db(self.db)
        elif not self.registry.component_db_declared:
            # With no db of its own, declare what the USER put on the registry
            # rather than a flat None. This runs before component discovery, so
            # registry.dbs can only hold dbs passed to Registry(...) at this
            # point, never an agent-private one collected from the served tree
            # - and re-running it later must not reach for that list either.
            self.registry.declare_component_db(self.registry.dbs[0] if self.registry.dbs else None)

        # The catalog db also goes first in registry.dbs, so rehydration that
        # walks the list meets it before any component-private db. Ordering is
        # a convenience here, not the contract - the declaration above is what
        # Studio resolves - so an id already taken by another db is left to
        # add_db's own duplicate-id warning rather than warned about twice.
        if self.db is not None and isinstance(self.db, BaseDb):
            existing_index = next(
                (index for index, existing in enumerate(self.registry.dbs) if existing is self.db), None
            )
            if existing_index is None:
                self.registry.add_db(self.db)
                existing_index = next(
                    (index for index, existing in enumerate(self.registry.dbs) if existing is self.db), None
                )
            if existing_index is not None and existing_index > 0:
                self.registry.dbs.insert(0, self.registry.dbs.pop(existing_index))

        registered_agents = [agent for agent in self.agents or [] if isinstance(agent, (Agent, BaseExternalAgent))]
        if registered_agents:
            existing_agents = {aid: a for a in self.registry.agents if (aid := getattr(a, "id", None)) is not None}
            for agent in registered_agents:
                agent_id = getattr(agent, "id", None)
                if agent_id is None or self._owned_by_manager(agent):
                    continue
                existing_agent = existing_agents.get(agent_id)
                if existing_agent is not None:
                    if existing_agent is not agent:
                        log_warning(
                            f"Registry: multiple distinct agents share id '{agent_id}'. The registry keeps "
                            "the first, so Studio and registry-backed dispatch resolve that one, while "
                            "this AgentOS keeps serving the one it was constructed with over HTTP - the "
                            "same id resolves to different objects on the two surfaces. Give them "
                            "distinct ids."
                        )
                    continue
                self.registry.agents.append(agent)
                existing_agents[agent_id] = agent

        if self._teams:
            existing_teams = {tid: t for t in self.registry.teams if (tid := getattr(t, "id", None)) is not None}
            for team in self._teams:
                team_id = getattr(team, "id", None)
                if team_id is None or self._owned_by_manager(team):
                    continue
                existing_team = existing_teams.get(team_id)
                if existing_team is not None:
                    if existing_team is not team:
                        log_warning(
                            f"Registry: multiple distinct teams share id '{team_id}'. The registry keeps "
                            "the first, so Studio and registry-backed dispatch resolve that one, while "
                            "this AgentOS keeps serving the one it was constructed with over HTTP - the "
                            "same id resolves to different objects on the two surfaces. Give them "
                            "distinct ids."
                        )
                    continue
                self.registry.teams.append(team)
                existing_teams[team_id] = team

        if self._workflows:
            existing_workflows = {
                wid: w for w in self.registry.workflows if (wid := getattr(w, "id", None)) is not None
            }
            for workflow in self._workflows:
                workflow_id = getattr(workflow, "id", None)
                if self.registry.is_component_excluded(workflow):
                    continue
                if workflow_id is None:
                    continue
                existing_workflow = existing_workflows.get(workflow_id)
                if existing_workflow is not None:
                    if existing_workflow is not workflow:
                        log_warning(
                            f"Registry: multiple distinct workflows share id '{workflow_id}'. The registry keeps "
                            "the first, so Studio and registry-backed dispatch resolve that one, while "
                            "this AgentOS keeps serving the one it was constructed with over HTTP - the "
                            "same id resolves to different objects on the two surfaces. Give them "
                            "distinct ids."
                        )
                    continue
                self.registry.workflows.append(workflow)
                existing_workflows[workflow_id] = workflow

    def _populate_registry_knowledge(self) -> None:
        """Add knowledge instances to the registry so stored components resolve them by name.

        Sources are the contents_db-backed instances collected by
        ``_auto_discover_knowledge_instances`` (which also feed the knowledge
        routes) plus every named instance handed to the AgentOS ``knowledge``
        param: registry resolution is by name and needs no ``contents_db``.
        Agent- and team-attached knowledge is added by the component walk in
        ``_populate_registry_components``.
        """
        if self.registry is None:
            self.registry = Registry()

        manager_owners: List[Union[Agent, Team]] = [*self._agents, *self._teams]
        manager_knowledge = [owner.knowledge for owner in manager_owners if self._owned_by_manager(owner)]
        for kb in self.knowledge_instances or []:
            # Keep manager-only knowledge out of the registry. Knowledge declared
            # on the OS or another component is still shared with the registry.
            if any(kb is private for private in manager_knowledge):
                continue
            self.registry.add_knowledge(kb, mirrored=True)
        for kb in self.knowledge or []:
            self.registry.add_knowledge(kb, mirrored=True)

    def _iter_component_carriers(self) -> Iterator[Any]:
        """Every served component that can carry a toolkit: top-level
        agents and teams, team members recursively, and the agents/teams
        executing workflow steps (nested step containers included)."""
        seen: Set[int] = set()

        def visit(component: Any):
            if component is None or id(component) in seen:
                return
            seen.add(id(component))
            yield component
            # members may be a callable factory, which is truthy but not
            # iterable; only a materialized list can be walked, and a
            # factory cannot be called safely at construction time.
            members = getattr(component, "members", None)
            if isinstance(members, list):
                for member in members:
                    yield from visit(member)

        for top in [*self._agents, *self._teams]:
            yield from visit(top)

        def visit_steps(steps: Any):
            # steps may be a Steps container rather than a plain list --
            # WorkflowSteps accepts one at the top level, and a bare
            # container here would otherwise skip the whole subtree. A tuple
            # is a step list too, in both spellings.
            if not isinstance(steps, (list, tuple)):
                inner = getattr(steps, "steps", None)
                if steps is None or not isinstance(inner, (list, tuple)):
                    return
                steps = inner
            for step in steps:
                # Containers can reference each other; without this the
                # walk recurses until the stack dies, taking the whole
                # application down at construction time.
                if id(step) in seen:
                    continue
                # An agent or team may BE the step, with no Step wrapper
                # around it, and carries toolkits exactly like a wrapped
                # executor does. visit() records the id, which is what keeps
                # the guard above meaningful, so nothing marks it here.
                yield from visit(step)
                for attr in ("agent", "team"):
                    yield from visit(getattr(step, attr, None))
                # Every container a step can be: Loop, Parallel and
                # Condition hold steps, Condition also else_steps, Router
                # holds choices, and a nested Workflow its own step list.
                for attr in ("steps", "else_steps", "choices"):
                    yield from visit_steps(getattr(step, attr, None))
                nested = getattr(step, "workflow", None)
                if nested is not None and id(nested) not in seen:
                    seen.add(id(nested))
                    yield from visit_steps(getattr(nested, "steps", None))

        for workflow in self._workflows:
            yield from visit_steps(getattr(workflow, "steps", None))

    def _bind_company_tools(self) -> None:
        """Give Company toolkits this OS's configured transports and blocking result checks."""
        if self.company is None:
            return
        from weakref import ref

        from agno.company.routines import _RoutineResultGuardrail
        from agno.tools.company import CompanyTools
        from agno.tools.company_files import CompanyFileTools

        company = self.company

        def bind(entries: Any) -> bool:
            found = False
            for entry in entries or []:
                toolkit = getattr(entry, "source_toolkit", None) or entry
                if isinstance(toolkit, CompanyFileTools):
                    # Its refused writes fail a Routine run through the same result check.
                    found = True
                if isinstance(toolkit, CompanyTools):
                    found = True
                    if not toolkit._interfaces_explicit:
                        toolkit.interfaces = self.interfaces
                    if toolkit.registry is None:
                        toolkit.registry = self.registry
                    toolkit._schedule_db = self.db
                    # Keep owner lookup live without copying the OS into per-run toolkits.
                    toolkit._agent_os_ref = ref(self)
                    toolkit._automation_history_retention_days = company.automation_history_retention_days
                    toolkit.user_isolation = toolkit.user_isolation or bool(
                        self.user_isolation
                        or (
                            self.authorization
                            and self.authorization_config is not None
                            and self.authorization_config.user_isolation
                        )
                    )
            return found

        # Toolkits published only through MCPConfig(tools=...) are served without a component.
        bind(getattr(self.mcp_config, "tools", None))
        for component in self._iter_component_carriers():
            found = bind(getattr(component, "tools", None))
            if found and hasattr(component, "post_hooks"):
                hooks = list(component.post_hooks or [])
                if not any(isinstance(getattr(hook, "__self__", hook), _RoutineResultGuardrail) for hook in hooks):
                    hooks.append(_RoutineResultGuardrail())
                    component.post_hooks = hooks

    def _warn_on_foreign_studio_registries(self) -> None:
        """Warn when a served component carries a Studio toolkit bound to a
        different Registry than the one this OS populates.

        This is the likeliest zero-wiring mistake: StudioTools(registry=reg)
        built against one registry while AgentOS mints or holds another.
        Everything then appears to work - drafts save, publish works - but the
        OS's code-defined components are invisible to Studio, with no error
        anywhere. Adopting the tool's registry or rebinding the tool silently
        would both be surprising, so the split is loud instead.
        """
        from agno.tools.studio import StudioTools
        from agno.tools.studio_runner import StudioRunnerTools

        for component in self._iter_component_carriers():
            tools = getattr(component, "tools", None)
            # tools may be a callable factory; only a materialized list can be
            # inspected here, and a factory cannot be called safely at
            # construction time.
            if not isinstance(tools, list):
                continue
            for tool in tools:
                if not isinstance(tool, (StudioTools, StudioRunnerTools)):
                    continue
                component_label = getattr(component, "id", None) or getattr(component, "name", None)
                tool_registry = getattr(tool, "registry", None)
                if tool_registry is not None and tool_registry is not self.registry:
                    log_warning(
                        f"Component '{component_label}' carries {type(tool).__name__} bound to a different "
                        "Registry than this AgentOS populates: the OS's code-defined agents, teams, and "
                        "workflows will be invisible to it. Pass that registry to AgentOS (registry=...), "
                        "or construct the toolkit with the OS's registry."
                    )
                # No catalog db means every Studio WRITE refuses. Say so here:
                # the alternative to refusing is adopting a component-private
                # db and writing a catalog no OS surface serves, and a silent
                # success is the worse of the two failures.
                #
                # Only StudioTools: StudioRunnerTools registers no write tools
                # and lists and dispatches code-defined components perfectly
                # well with no db at all. And the question is what the TOOL
                # will resolve, which is its own registry's answer - the
                # warning above exists precisely because that can differ from
                # this OS's.
                tool_registry_db = tool_registry.resolve_component_db() if tool_registry is not None else None
                if isinstance(tool, StudioTools) and getattr(tool, "_db", None) is None and tool_registry_db is None:
                    log_warning(
                        f"Component '{component_label}' carries {type(tool).__name__} but this AgentOS has no "
                        "database that can back the component catalog, so every Studio write will answer "
                        "db_not_configured. Pass a synchronous db to AgentOS (db=...), or give the toolkit "
                        "its own (StudioTools(db=...))."
                    )

    def _populate_registry_managers(self) -> None:
        """Add memory and session summary managers from agents/teams to the registry.

        Each manager is tagged with a generated id of the form `{owner_id}__{kind}` so
        it can be looked up later. Managers are deduplicated by that id.
        """
        if self.registry is None:
            self.registry = Registry()

        registry = self.registry
        memory_by_id = {mid: m for m in registry.memory_managers if (mid := getattr(m, "id", None)) is not None}
        summary_by_id = {
            sid: s for s in registry.session_summary_managers if (sid := getattr(s, "id", None)) is not None
        }

        def _register(owner: Any, owner_type: str) -> None:
            if registry.is_component_excluded(owner):
                return
            owner_id = getattr(owner, "id", None)

            mm = getattr(owner, "memory_manager", None)
            if mm is not None:
                mm_id = getattr(mm, "id", None)
                if mm_id is not None:
                    existing = memory_by_id.get(mm_id)
                    if existing is not None:
                        if existing is not mm:
                            log_warning(
                                f"Registry: multiple distinct memory managers share id '{mm_id}'; keeping "
                                "the first. Give them distinct ids to avoid one shadowing the other."
                            )
                    else:
                        mm.owner_id = owner_id
                        mm.owner_type = owner_type
                        registry.memory_managers.append(mm)
                        memory_by_id[mm_id] = mm

            sm = getattr(owner, "session_summary_manager", None)
            if sm is not None:
                sm_id = getattr(sm, "id", None)
                if sm_id is not None:
                    existing = summary_by_id.get(sm_id)
                    if existing is not None:
                        if existing is not sm:
                            log_warning(
                                f"Registry: multiple distinct session summary managers share id '{sm_id}'; "
                                "keeping the first. Give them distinct ids to avoid one shadowing the other."
                            )
                    else:
                        sm.owner_id = owner_id
                        sm.owner_type = owner_type
                        registry.session_summary_managers.append(sm)
                        summary_by_id[sm_id] = sm

        for agent in self._agents:
            _register(agent, "agent")
        for team in self._teams:
            _register(team, "team")

    def _populate_registry_components(self) -> None:
        """Auto-populate the registry with components found in agents, teams and workflows.

        Recursively walks every agent, team and workflow (including nested teams,
        workflow steps and branch/route steps) and collects the models, tools,
        databases and vector databases they reference. This keeps the registry,
        and therefore ``GET /registry``, consistent with what is actually wired
        into the AgentOS without requiring components to be declared twice.

        The registry owns deduplication and cache invalidation (see
        ``Registry.add_*``): models/dbs/vector dbs dedupe by id/name, toolkits by
        (type, name, function set), and other callables by equality. User-provided
        registry components and instances shared across many agents are never
        duplicated, and user objects are only referenced, never mutated. The walk
        degrades gracefully: a malformed node is skipped rather than failing
        AgentOS construction.
        """
        if self.registry is None:
            self.registry = Registry()

        try:
            # External adapters are not in self._agents; the walk takes their sandboxes.
            external_agents = [a for a in self.agents or [] if isinstance(a, BaseExternalAgent)]
            collect_components_from_os(
                [a for a in self._agents if not self._owned_by_manager(a)] + external_agents,
                [t for t in self._teams if not self._owned_by_manager(t)],
                self._workflows,
                self.registry,
            )
        except Exception as e:
            log_debug(f"Registry auto-population skipped: {e}")

    def _setup_tracing(self) -> None:
        """Set up OpenTelemetry tracing for this AgentOS.

        Uses the AgentOS db if provided, otherwise falls back to the first available
        database from agents/teams/workflows.
        """
        # Use AgentOS db if explicitly provided
        if self.db is not None:
            setup_tracing_for_os(db=self.db)
            return

        # Fall back to finding the first available database
        db: Optional[Union[BaseDb, AsyncBaseDb, RemoteDb]] = None

        for agent in self.agents or []:
            if isinstance(agent, (Agent, BaseExternalAgent)) and agent.db is not None:
                db = agent.db
                break

        if db is None:
            for team in self._teams:
                if team.db:
                    db = team.db
                    break

        if db is None:
            for workflow in self._workflows:
                if workflow.db:
                    db = workflow.db
                    break

        if db is None:
            log_warning(
                "tracing=True but no database found. "
                "Provide 'db' parameter to AgentOS or to at least one agent/team/workflow."
            )
            return

        setup_tracing_for_os(db=db)

    def get_app(self) -> FastAPI:
        # Pick up caller changes before routers capture settings for authentication.
        overrides = {}
        if self._api_docs is not None:
            overrides["api_docs_enabled"] = self._api_docs
        if self.authorization and not self.settings.authorization_enabled:
            overrides["authorization_enabled"] = True
        if overrides:
            self.settings = self.settings.model_copy(update=overrides)

        if self.public is not None:
            from agno.os.public import PublicSurface

            if not isinstance(self.public, PublicSurface):
                raise ValueError("AgentOS.public must be a PublicSurface")
            self.public = self.public._bind(self)
        # Pick up MCP tools added to the registry after construction, before the
        # lifespan that connects them is assembled below
        collect_mcp_tools_from_registry(self.registry, self.mcp_tools)

        if self.base_app:
            fastapi_app = self.base_app

            # get_app() on a base_app mutates that app in place, so a second call (e.g. via
            # get_routes()) must not prepare it again: it would nest the combined lifespan
            # inside a new one (double db init, an orphaned MCP session manager) and mount
            # a second copy of every route.
            if self._base_app_prepared:
                return fastapi_app

            if self._api_docs is False:
                for route in _fastapi_docs_routes(fastapi_app):
                    fastapi_app.router.routes.remove(route)

            # Initialize MCP server if enabled
            if self.mcp and self._mcp_app is None:
                try:
                    from agno.os.mcp import get_mcp_server
                except ImportError as e:
                    raise ImportError(
                        "`fastmcp` not installed. It is required for `mcp=True`. "
                        "Please install it using `pip install fastmcp`."
                    ) from e

                self._mcp_app = get_mcp_server(self)

            # Collect all lifespans that need to be combined
            lifespans = []

            # The user provided lifespan
            if self.lifespan:
                # Wrap the user lifespan with agent_os parameter
                wrapped_lifespan = self._add_agent_os_to_lifespan_function(self.lifespan)
                lifespans.append(wrapped_lifespan)

            # The provided app's existing lifespan
            if fastapi_app.router.lifespan_context:
                lifespans.append(fastapi_app.router.lifespan_context)

            # The MCP tools lifespan
            if self.mcp_tools:
                lifespans.append(partial(mcp_lifespan, mcp_tools=self.mcp_tools))

            # The /mcp server lifespan
            if self.mcp and self._mcp_app:
                lifespans.append(self._mcp_app.lifespan)

            # MCP sign-in follows the JWT auth the app starts with
            if self.mcp and self.mcp_auth is not None:
                lifespans.append(partial(_mcp_sign_in_lifespan, agent_os=self))

            # The async database lifespan
            lifespans.append(partial(db_lifespan, agent_os=self))

            if self.company is not None:
                from agno.company.bootstrap import _company_lifespan

                lifespans.append(partial(_company_lifespan, agent_os=self))

            if self._manager is not None:
                lifespans.append(partial(manager_lifespan, agent_os=self))

            # The interface lifespan
            lifespans.append(partial(interface_lifespan, agent_os=self))

            # The scheduler lifespan (after db so tables exist)
            if self._scheduler_enabled and self.db is not None:
                lifespans.append(partial(scheduler_lifespan, agent_os=self))

            # The metrics lifespan (after db so tables exist)
            if self.settings.metrics_calculation_enabled:
                lifespans.append(partial(metrics_lifespan, agent_os=self))

            # The durable job queue worker (after db so tables exist)
            if self.queue is not None and self.queue.durable:
                lifespans.append(partial(queue_lifespan, agent_os=self))

            # Launch telemetry starts here, after any pre-fork application
            # construction and after substantive worker startup lifespans.
            if self.telemetry:
                lifespans.append(partial(agent_os_telemetry_lifespan, agent_os=self))

            # The httpx client cleanup lifespan (should be last to close after other lifespans)
            lifespans.append(http_client_lifespan)

            # Combine lifespans and set them in the app
            if lifespans:
                fastapi_app.router.lifespan_context = _combine_app_lifespans(lifespans, self)

        else:
            lifespans = []

            # User provided lifespan
            if self.lifespan:
                lifespans.append(self._add_agent_os_to_lifespan_function(self.lifespan))

            # MCP tools lifespan
            if self.mcp_tools:
                lifespans.append(partial(mcp_lifespan, mcp_tools=self.mcp_tools))

            # MCP server lifespan (reuse an app built by an earlier get_app() call -- a
            # rebuilt one would orphan the started StreamableHTTP session manager)
            if self.mcp:
                if self._mcp_app is None:
                    try:
                        from agno.os.mcp import get_mcp_server
                    except ImportError as e:
                        raise ImportError(
                            "`fastmcp` not installed. It is required for `mcp=True`. "
                            "Please install it using `pip install fastmcp`."
                        ) from e

                    self._mcp_app = get_mcp_server(self)
                lifespans.append(self._mcp_app.lifespan)

            # MCP sign-in follows the JWT auth the app starts with
            if self.mcp and self.mcp_auth is not None:
                lifespans.append(partial(_mcp_sign_in_lifespan, agent_os=self))  # type: ignore

            # Async database initialization lifespan
            lifespans.append(partial(db_lifespan, agent_os=self))  # type: ignore

            if self.company is not None:
                from agno.company.bootstrap import _company_lifespan

                lifespans.append(partial(_company_lifespan, agent_os=self))

            if self._manager is not None:
                lifespans.append(partial(manager_lifespan, agent_os=self))

            # The interface lifespan
            lifespans.append(partial(interface_lifespan, agent_os=self))  # type: ignore

            # The scheduler lifespan (after db so tables exist)
            if self._scheduler_enabled and self.db is not None:
                lifespans.append(partial(scheduler_lifespan, agent_os=self))

            # The metrics lifespan (after db so tables exist)
            if self.settings.metrics_calculation_enabled:
                lifespans.append(partial(metrics_lifespan, agent_os=self))

            # The durable job queue worker (after db so tables exist)
            if self.queue is not None and self.queue.durable:
                lifespans.append(partial(queue_lifespan, agent_os=self))

            # Launch telemetry starts here, after any pre-fork application
            # construction and after substantive worker startup lifespans.
            if self.telemetry:
                lifespans.append(partial(agent_os_telemetry_lifespan, agent_os=self))

            # The httpx client cleanup lifespan (should be last to close after other lifespans)
            lifespans.append(http_client_lifespan)

            final_lifespan = _combine_app_lifespans(lifespans, self) if lifespans else None
            fastapi_app = self._make_app(lifespan=final_lifespan)

        self._add_built_in_routes(app=fastapi_app)

        self._auto_discover_databases()
        self._auto_discover_media_storage()
        self._auto_discover_knowledge_instances()
        self._populate_registry_knowledge()

        # Collect models, tools, dbs and vector dbs from the agent/team/workflow tree
        self._bind_company_tools()
        self._populate_registry_components()

        routers = [
            get_session_router(dbs=self.dbs, media_storage=self.media_storage),
            get_media_router(dbs=self.dbs, media_storage=self.media_storage, settings=self.settings),
            get_memory_router(dbs=self.dbs),
            get_learnings_router(dbs=self.dbs, settings=self.settings),
            get_eval_router(
                dbs=self.dbs,
                agents=self._agents or None,  # type: ignore[arg-type]
                teams=self._teams or None,  # type: ignore[arg-type]
                settings=self.settings,
                eval_suites=self._eval_suites,
            ),
            get_metrics_router(
                dbs=self.dbs,
                settings=self.settings,
                role_store=self._authz_role_store,
                auth_enabled=self._auth_configured(),
            ),
            get_knowledge_router(knowledge_instances=self.knowledge_instances, settings=self.settings, agent_os=self),
            get_traces_router(dbs=self.dbs),
            get_database_router(self, settings=self.settings),
            get_filesystem_router(self, settings=self.settings),
        ]
        if self.company is not None:
            from agno.os.routers.company.details import get_company_details_router
            from agno.os.routers.company.files import get_company_files_router
            from agno.os.routers.company.goals import get_goals_router
            from agno.os.routers.company.heartbeat import get_heartbeat_router
            from agno.os.routers.company.playbook import get_playbook_router
            from agno.os.routers.company.projects import get_projects_router
            from agno.os.routers.company.runs import get_company_runs_router
            from agno.os.routers.company.tasks import get_tasks_router

            routers.append(get_company_details_router(self))
            routers.append(get_goals_router(db=self._company_db, settings=self.settings, schedule_db=self.db))
            routers.append(get_heartbeat_router(self))
            routers.append(get_projects_router(db=self._company_db, settings=self.settings))
            routers.append(
                get_tasks_router(db=self._company_db, settings=self.settings, registry=self.registry, agent_os=self)
            )
            routers.append(get_playbook_router(db=self._company_db, settings=self.settings, config=self.company))
            routers.append(get_company_runs_router(self))
            routers.append(get_company_files_router(self))
        # Routes that require a database
        if self.db is not None:
            if isinstance(self.db, BaseDb):
                routers.append(get_components_router(os_db=self.db, registry=self.registry))
            else:
                routers.append(_get_disabled_feature_router("/components", "Components", "sync db (BaseDb)"))
            routers.append(
                get_schedule_router(
                    os_db=self.db,
                    settings=self.settings,
                    include_agents=self.agents,
                    include_teams=self.teams,
                    include_workflows=self.workflows,
                    agent_os=self,
                )
            )
            routers.append(get_approval_router(os_db=self.db, settings=self.settings))
            routers.append(get_service_accounts_router(os_db=self._service_account_db, settings=self.settings))
        else:
            log_debug(
                "Components, Scheduler, Approval, and Service Account routers not enabled: "
                "requires a db to be provided to AgentOS"
            )
            for prefix, tag in [
                ("/components", "Components"),
                ("/schedules", "Schedules"),
                ("/approvals", "Approvals"),
                ("/service-accounts", "Service Accounts"),
            ]:
                routers.append(_get_disabled_feature_router(prefix, tag, "db"))

        # Registry router
        if self.registry is not None:
            routers.append(get_registry_router(registry=self.registry))
        else:
            log_debug("Registry router not enabled: requires a registry to be provided to AgentOS")
            routers.append(_get_disabled_feature_router("/registry", "Registry", "registry"))

        # Roles admin API (/authz, from an Authorization object) and the user directory API (/users,
        # from a top-level user_directory; open on a no-auth OS). Registered HERE, with the other
        # built-in routers, so it lands ahead of the MCP catch-all mount added just below: a router
        # included after get_app() returns sits behind that mount and 404s on any OS with
        # mcp_server=True.
        routers.extend(self._admin_api_routers())

        for router in routers:
            self._add_router(fastapi_app, router)

        # Mount MCP if needed
        if self.mcp:
            self._mount_mcp_app(fastapi_app)

        # Install on both owned and caller-supplied apps, unless a typed handler
        # already handles this conflict. A catch-all Exception handler remains the
        # server-error fallback; it should not turn routine conflicts into errors.
        async def busy_handler(_: Request, exc: Exception) -> JSONResponse:
            # Handle this expected conflict without the catch-all handler's re-raise,
            # which makes Uvicorn close the connection serving the request.
            status_code = getattr(exc, "status_code", 409)
            log_warning(f"{type(exc).__name__}: {status_code} {exc}")
            return JSONResponse(status_code=status_code, content=_error_body(str(exc), exc))

        # A busy session and a busy agent: a caller-supplied app has no catch-all handler to
        # read their 409 from, so without these it answers 500.
        for conflict in (SessionBusyError, AgentBusyError):
            if not any(error_type in fastapi_app.exception_handlers for error_type in (conflict, AgnoError)):
                fastapi_app.add_exception_handler(conflict, busy_handler)

        if not self._app_set:

            @fastapi_app.exception_handler(RequestValidationError)
            async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
                log_error(f"Validation error (422): {exc.errors()}")
                # Delegate the body to FastAPI's own handler: pydantic v2 puts the live
                # exception object in ``ctx["error"]`` for any validator that raised
                # ValueError, so the errors list must be run through ``jsonable_encoder``
                # before it can be a JSON body. Building it here by hand is what made every
                # custom validator answer 500 instead of 422.
                return await request_validation_exception_handler(request, exc)

            @fastapi_app.exception_handler(HTTPException)
            async def http_exception_handler(_, exc: HTTPException) -> JSONResponse:
                log_error(f"HTTP exception: {exc.status_code} {exc.detail}")
                return JSONResponse(
                    status_code=exc.status_code,
                    content=_error_body(str(exc.detail), exc),
                    headers=getattr(exc, "headers", None),
                )

            @fastapi_app.exception_handler(MigrationRequiredError)
            async def migration_required_handler(_: Request, exc: MigrationRequiredError) -> JSONResponse:
                # The message names the table and the two ways to migrate it. It is written for the
                # caller and holds no connection detail, so it is the response.
                log_error(f"Migration required: {exc}")
                return JSONResponse(status_code=exc.status_code, content=_error_body(str(exc), exc))

            @fastapi_app.exception_handler(HTTPStatusError)
            async def http_status_error_handler(_: Request, exc: HTTPStatusError) -> JSONResponse:
                status_code = exc.response.status_code
                detail = exc.response.text
                log_error(f"Downstream server returned HTTP status error: {status_code} {detail}")
                return JSONResponse(
                    status_code=status_code,
                    content={"detail": detail},
                )

            @fastapi_app.exception_handler(Exception)
            async def general_exception_handler(_: Request, exc: Exception) -> JSONResponse:
                import traceback

                log_error(f"Unhandled exception:\n{traceback.format_exc(limit=5)}")

                status_code = getattr(exc, "status_code", 500)
                # 4xx exceptions that carry their own status wrote their
                # message for the client; 5xx details must never echo
                # str(exc) - unhandled server errors are routinely store or
                # driver failures whose text carries connection strings, SQL
                # fragments, and hostnames. The full traceback is in the
                # server log above; the wire gets the exception type only.
                detail = str(exc) if status_code < 500 else f"Internal server error ({type(exc).__name__})"
                return JSONResponse(
                    status_code=status_code,
                    content=_error_body(detail, exc),
                )

        from agno.os.scopes import get_default_scope_mappings

        scope_mappings = get_default_scope_mappings(company=self.company is not None)
        # Use each interface's actual mount prefix. Interfaces that authenticate
        # their own requests are excluded from the central authorization layer.
        for interface in self.interfaces:
            if not getattr(interface, "authenticates_own_requests", False):
                scope_mappings.update(interface.get_scope_mappings())
        fastapi_app.state.scope_mappings = scope_mappings
        # Discovery follows live registrations without adding grants to route requirements.
        fastapi_app.state.component_scopes = self._component_scopes

        # Update CORS middleware
        origin_policy = update_cors_middleware(
            fastapi_app,
            self.cors_allowed_origins,
            origin_regex=self.cors.origin_regex if self.cors is not None else None,
            merge_existing=self.cors.merge_base_app if self.cors is not None else True,
        )
        fastapi_app.state.cors_origin_policy = origin_policy
        self._cors_origin_policy = origin_policy

        # Set agent_os_id and cors_allowed_origins on app state
        # This allows middleware (like JWT) to access these values
        fastapi_app.state.agent_os_id = self.id
        fastapi_app.state.cors_allowed_origins = self.cors_allowed_origins
        # The schedule permission check resolves a suite run endpoint to the suite's agent or team
        fastapi_app.state.eval_suites = self._eval_suites

        # Store internal service token for scheduler auth bypass
        if self._internal_service_token:
            fastapi_app.state.internal_service_token = self._internal_service_token
        if self._scheduler_token:
            fastapi_app.state.scheduler_token = self._scheduler_token
            fastapi_app.state.scheduler_account = self._scheduler_account
            fastapi_app.state.scheduler_account_db = self._service_account_db

        # Install the single auth layer whenever any credential is configured. It
        # covers the REST routes and the mounted /mcp app together (one middleware on
        # the parent app), so the mounted sub-app carries no auth code of its own.
        security_key = self.settings.os_security_key if self.settings else None
        jwt_env_configured = bool(getenv("JWT_VERIFICATION_KEY") or getenv("JWT_JWKS_FILE"))
        if not self.authorization and (self.user_directory is not None or self.user_isolation):
            # A user directory or per-user isolation without authorization is a valid, intentional
            # shape for local/demo use: a run's user_id registers the person (a roster fills in) and
            # scopes that run's own data. What it is NOT, without a verified identity, is a security
            # boundary -- the caller asserts their own user_id, so the directory's `disabled` flag and
            # isolation are ADVISORY here, not enforced. Warn (don't raise) so an operator who expected
            # enforcement knows to add authorization.
            log_warning(
                "AgentOS has user_directory or user_isolation set without authorization. The user_id on each "
                "request comes from the caller and is not verified, so a disabled user can send a different "
                "user_id and any caller can read another user's data by sending theirs. This is fine for local "
                "development. To enforce it, set AgentOS(authorization=True) and configure JWT_VERIFICATION_KEY "
                "or JWT_JWKS_FILE."
            )
        if self.authorization and jwt_env_configured and security_key:
            log_warning(
                "Both JWT configuration (JWT_VERIFICATION_KEY or JWT_JWKS_FILE) and OS_SECURITY_KEY are set. "
                "With authorization=True, only JWT authorization will be used. "
                "Consider removing OS_SECURITY_KEY from your environment."
            )

        # The verifier is the *capability* to check ``agno_pat_`` tokens and exists
        # whenever there is a db to verify against. It must be on app.state even when
        # no auth is configured here: the WS authenticate action, the REST dependency,
        # and any manually added JWTMiddleware all resolve it at request time. Whether
        # a request is *required* to authenticate is a separate policy decision -- the
        # middleware below only installs when the operator configured a base auth
        # mechanism, so a db alone never locks an instance down.
        service_account_verifier = self._get_service_account_verifier()
        if service_account_verifier is not None:
            fastapi_app.state.service_account_verifier = service_account_verifier

        if self.public is not None:
            from contextlib import asynccontextmanager

            from agno.os.public._middleware import PublicMiddleware
            from agno.os.public._policy import PublicRoutePolicy

            fastapi_app.state.public_route_policy = PublicRoutePolicy(self.public, self)

            original_lifespan = fastapi_app.router.lifespan_context

            @asynccontextmanager
            async def public_lifespan(app):
                assert self.public is not None
                await self.public._limiter._aprepare()
                async with original_lifespan(app) as state:
                    yield state

            fastapi_app.router.lifespan_context = public_lifespan
            fastapi_app.add_middleware(
                PublicMiddleware,
                surface=self.public,
                agent_os=self,
                policy=fastapi_app.state.public_route_policy,
                origin_policy=origin_policy,
            )

        auth_configured = self._auth_configured()
        if auth_configured:
            # In JWT mode the security key is ignored (JWT takes precedence), matching
            # get_effective_auth_mode; pass None so the middleware doesn't fall back to it.
            effective_key = None if (self.authorization or jwt_env_configured) else security_key
            self._add_auth_middleware(fastapi_app, security_key=effective_key)
        elif self.user_directory is not None or self.user_isolation:
            # No auth middleware is installed (that path seeds identity as a side effect), but a
            # no-auth directory / isolation still key off the request's self-asserted user_id. Seed
            # the directory store, record the isolation flag, and install a lightweight middleware
            # that resolves the user_id (query string, never the body) to provision the directory
            # and enable isolation scoping on any endpoint -- matching the authenticated path.
            if self.user_directory is not None:
                self._seed_user_directory(fastapi_app)
            fastapi_app.state.user_isolation_enabled = self.user_isolation

            from agno.os.middleware.no_auth_identity import NoAuthIdentityMiddleware

            fastapi_app.add_middleware(NoAuthIdentityMiddleware, user_isolation=self.user_isolation)

        # Under mcp_auth, the OAuth flow routes must be reachable without an agno bearer.
        # AgentOS exempts them on the AuthMiddleware it installs itself, but an agno
        # JWTMiddleware installed MANUALLY on a base_app carries its own exclusions that
        # agno cannot amend. Fail fast (with the exact paths) rather than 401 connector
        # discovery. (Only agno's own AuthMiddleware is inspected; see the method docstring.)
        self._check_mcp_auth_middleware_composition(fastapi_app)
        # Interfaces that verify their own requests (Slack) skip the auth middleware and read this flag
        from agno.os.auth import _has_authorization_middleware

        fastapi_app.state.authorization_enabled = bool(self.authorization) or _has_authorization_middleware(fastapi_app)

        from agno.os.authz.run_context import RunAuthorizationMiddleware

        fastapi_app.add_middleware(RunAuthorizationMiddleware, authorization_app=fastapi_app)

        # Add trailing slash normalization middleware
        from agno.os.middleware.trailing_slash import TrailingSlashMiddleware

        fastapi_app.add_middleware(TrailingSlashMiddleware)

        if self.mcp:
            from agno.os.middleware.mcp_routing import MCPRoutingMiddleware, validate_mcp_routes

            # mcp=True serves the default tools; this config only carries routing settings.
            routing_config = self.mcp_config if self.mcp_config is not None else MCPConfig(default_tools=True)
            if self.mcp_auth is not None and (
                routing_config.path != "/mcp" or routing_config.path_aliases or routing_config.root_host
            ):
                raise ValueError(
                    "Custom MCP routing does not yet support OAuth resource discovery; use the native /mcp path"
                )
            validate_mcp_routes(fastapi_app, routing_config, self._mcp_app)
            fastapi_app.add_middleware(MCPRoutingMiddleware, config=routing_config)

        # Preflights and auth/admission failures use the same configured CORS policy.
        cors = [middleware for middleware in fastapi_app.user_middleware if _is_cors_middleware(middleware)]
        fastapi_app.user_middleware[:] = cors + [
            middleware for middleware in fastapi_app.user_middleware if not _is_cors_middleware(middleware)
        ]

        if self.base_app is not None:
            self._base_app_prepared = True

        if self._manager is not None:
            self._schedule_app = fastapi_app
        return fastapi_app

    async def _should_provision_credentials(self) -> bool:
        store = self._authz_role_store
        if not self.auto_provision_dbs or store is None or not store._has_declared_accounts:
            return False
        db = self._service_account_db
        engine = getattr(db, "db_engine", None)
        if engine is None or engine.dialect.name not in ("sqlite", "postgresql"):
            return False
        from agno.db.sql.service_account_tokens import _is_new_account_table

        return await _is_new_account_table(db)

    async def _ainitialize_service_accounts(self, app: FastAPI, *, create_credentials: bool) -> None:
        from agno.os.service_accounts import _prepare_credentials

        if self._authz_role_store is None:
            return
        await self._authz_role_store._aprovision_service_accounts(self._service_account_db)
        await self._authz_role_store._araise_if_former_manager_policies()
        # An unnamed app has a random runtime ID. Its database is the stable namespace.
        await _prepare_credentials(
            app,
            deployment_id=(self.id or "") if self._explicit_id or self.name else "",
            explicit_id=bool(self._explicit_id),
            create=create_credentials,
        )

    def _get_service_account_verifier(self) -> Optional[Any]:
        """Get (lazily creating) the verifier for service account tokens.

        Account operations share the storage selected when AgentOS wires authorization.
        """
        if self._service_account_db is None:
            return None
        if self._service_account_verifier is None:
            from agno.os.service_accounts import ServiceAccountVerifier

            self._service_account_verifier = ServiceAccountVerifier(
                db=self._service_account_db,
                # Public deployments must see revocation on every replica before admitting a private run.
                cache_ttl_seconds=0 if self.public is not None else self.settings.service_account_cache_ttl_seconds,
            )
        return self._service_account_verifier

    def _get_mcp_auth_provider(self) -> Optional["AuthProvider"]:
        """The resolved fastmcp auth provider for the MCP endpoint, or None.

        Resolution (type checks, ``MultiAuth`` composition with the service-account
        verifier) happens once: ``get_mcp_server`` and the auth-middleware exemptions
        must see the same instance.
        """
        if self.mcp_auth is None:
            return None
        if self._resolved_mcp_auth is None:
            from agno.os.mcp_auth import resolve_mcp_auth

            self._resolved_mcp_auth = resolve_mcp_auth(self)
        return self._resolved_mcp_auth

    def mcp_auth_exempt_paths(self) -> List[str]:
        """The MCP OAuth routes that must be public (exempt from any auth middleware).

        When ``mcp_auth`` is set, connector clients (claude.ai, ChatGPT) hit discovery,
        ``/register``, ``/authorize``, ``/token`` and the ``/mcp`` challenge with no agno
        bearer, so those paths must not be behind the parent auth layer. AgentOS exempts
        them automatically on the middleware it installs; if you install your own JWT/auth
        middleware on a ``base_app``, pass these to its ``excluded_route_paths``. Returns
        ``[]`` when ``mcp_auth`` is unset.
        """
        provider = self._get_mcp_auth_provider()
        if provider is None:
            return []
        from agno.os.mcp_auth import mcp_auth_route_paths

        return mcp_auth_route_paths(provider)

    def _check_mcp_auth_middleware_composition(self, app: FastAPI) -> None:
        """Reject an mcp_auth deployment whose OAuth routes a manual agno auth middleware blocks.

        An agno ``JWTMiddleware`` (an alias of ``AuthMiddleware``) installed via
        ``app.add_middleware(JWTMiddleware, ...)`` on a ``base_app`` carries its own
        ``excluded_route_paths``, which AgentOS cannot amend. If it does not exempt the
        OAuth routes, connector discovery / DCR / the ``/mcp`` challenge 401 before FastMCP
        runs -- and silently, so it reads as a token problem. The AuthMiddleware AgentOS
        installs itself already carries the exemptions (so it is skipped here).

        Only agno's own ``AuthMiddleware`` is inspected. A THIRD-PARTY auth middleware
        (authlib, fastapi-users, a hand-rolled ``BaseHTTPMiddleware`` doing bearer
        validation) is not detected here -- AgentOS can't introspect an arbitrary
        middleware's exemptions -- so if you install one on a ``base_app`` you must exempt
        ``os.mcp_auth_exempt_paths()`` from it yourself. It fails closed either way (a 401
        at discovery, never an open endpoint).
        """
        exempt_paths = self.mcp_auth_exempt_paths()
        if not exempt_paths:
            return
        from agno.os.mcp_auth_agno import AgentOSAuth
        from agno.os.middleware.jwt import AuthMiddleware, jwt_kwargs_have_key_source

        if isinstance(self.mcp_auth, AgentOSAuth):
            # The sign-in provider checks the installed middleware when the app starts.
            return
        exempt = set(exempt_paths)
        for mw in getattr(app, "user_middleware", None) or []:
            cls = getattr(mw, "cls", None)
            if not (isinstance(cls, type) and issubclass(cls, AuthMiddleware)):
                continue
            kwargs = getattr(mw, "kwargs", None) or {}
            # A plain security-key / service-account layer (no JWT source) does not
            # 401 an unauthenticated request when no bearer is present the way a
            # JWT-validating one does; only the latter blocks the browser-driven flow.
            if not jwt_kwargs_have_key_source(kwargs):
                continue
            if exempt.issubset(set(kwargs.get("excluded_route_paths") or [])):
                continue  # this middleware already exempts the OAuth routes
            raise ValueError(
                "AgentOS(mcp_auth=...) with a manually-installed agno JWTMiddleware requires the OAuth "
                "flow routes to be exempted from it, or connector discovery (claude.ai / ChatGPT) is blocked "
                "with a 401 before it runs. Add these to your middleware's excluded_route_paths: "
                f"{sorted(exempt)} (get them from os.mcp_auth_exempt_paths() or "
                "agno.os.mcp_auth.mcp_auth_route_paths(provider)). Or let AgentOS manage auth via "
                "authorization=True instead of installing the middleware yourself."
            )

    def _add_auth_middleware(self, fastapi_app: FastAPI, security_key: Optional[str]) -> None:
        """Install the single AgentOS auth layer on the parent app.

        One ``AuthMiddleware`` covers JWTs, service-account tokens, the internal
        service token, and the OS security key across the REST routes AND the mounted
        ``/mcp`` app (Starlette runs parent-app middleware before dispatching to a
        mount), so no auth code lives on the mounted sub-app.

        Called whenever any credential is configured: ``authorization=True`` (JWT),
        an ``OS_SECURITY_KEY``, or a service-account verifier (a db is present).
        """
        from agno.os.middleware.jwt import AuthMiddleware, JWTValidator, build_jwt_middleware_kwargs
        from agno.os.scopes import AgentOSScope

        middleware_kwargs = build_jwt_middleware_kwargs(
            self.authorization_config,
            authorization=self.authorization,
            service_account_verifier=self._get_service_account_verifier(),
            issuer=self._authz_issuer,
        )
        # The top-level user_isolation flag is the primary spelling; OR it with the legacy
        # AuthorizationConfig(user_isolation=...) so either turns per-user scoping on.
        if self.user_isolation:
            middleware_kwargs["user_isolation"] = True
        middleware_kwargs["security_key"] = security_key
        middleware_kwargs["cors_origin_policy"] = getattr(fastapi_app.state, "cors_origin_policy", None)
        algorithm = middleware_kwargs["algorithm"]
        verification_keys = middleware_kwargs["verification_keys"]
        jwks_file = middleware_kwargs["jwks_file"]
        verify_audience = middleware_kwargs["verify_audience"]
        audience = middleware_kwargs.get("audience")
        admin_scope: Optional[str] = middleware_kwargs.get("admin_scope")
        user_isolation = middleware_kwargs.get("user_isolation", False)

        jwt_configured = bool(
            verification_keys or jwks_file or getenv("JWT_VERIFICATION_KEY") or getenv("JWT_JWKS_FILE")
        )
        # Fail fast at app construction (not on the first request) if RBAC was asked for
        # with no way to verify a JWT: otherwise every JWT and anonymous request would fall
        # through unauthenticated, silently serving an OPEN instance. AuthMiddleware enforces
        # the same invariant as a backstop for the manual add_middleware path.
        if self.authorization and not jwt_configured:
            raise ValueError(
                "AgentOS(authorization=True) requires a JWT verification key: set "
                "JWT_VERIFICATION_KEY or JWT_JWKS_FILE (or pass verification_keys / jwks_file via "
                "authorization_config). Without one, tokens cannot be verified so no identity is established "
                "and RBAC is not enforced. For service-account-only enforcement, use a db without either flag."
            )
        log_info("Adding AgentOS auth middleware" + (f" (JWT algorithm: {algorithm})" if jwt_configured else ""))

        # A JWT validator on app.state is only meaningful (and only constructible --
        # it requires a key) when JWT is actually configured. WebSocket JWT auth reads it.
        if jwt_configured:
            fastapi_app.state.jwt_validator = JWTValidator(
                verification_keys=verification_keys,
                jwks_file=jwks_file,
                algorithm=algorithm,
                issuer=middleware_kwargs.get("issuer"),
            )
        # Expose audience config + admin scope on app.state so WebSocket auth
        # (which does not flow through HTTP middleware) can honour them.
        fastapi_app.state.jwt_verify_audience = verify_audience
        fastapi_app.state.jwt_audience = audience
        fastapi_app.state.admin_scope = admin_scope or AgentOSScope.ADMIN.value
        # User isolation is opt-in and orthogonal to RBAC. When False (default)
        # JWT/RBAC still apply but the per-user DB wrapper and ownership gates
        # added by the user-scoped-DB work stay dormant.
        fastapi_app.state.user_isolation_enabled = user_isolation

        # Seed the pluggable AuthorizationProvider that the REST route gate, per-resource
        # gate, WebSocket gates, and MCP tool gate all resolve through. When nothing is
        # configured we leave app.state.authorization_provider unset and the resolver
        # falls back to the default ScopeAuthorizationProvider — so behaviour is exactly
        # v2.7's scope RBAC. A role_store or a custom provider is enforced at the SAME
        # four points instead.
        self._seed_authorization_provider(fastapi_app)
        # The user directory is a peer of the provider and seeded independently (it can be
        # used with plain scope RBAC and no managed roles).
        self._seed_user_directory(fastapi_app)

        # Only interfaces that verify the authenticity of their own inbound requests
        # (Slack HMAC, Telegram/WhatsApp webhook secrets -- see
        # BaseInterface.authenticates_own_requests) are excluded from the central auth
        # layer alongside the public routes. Interfaces that do NOT self-authenticate
        # (e.g. A2A) stay behind AuthMiddleware, so enabling authentication protects them
        # too. Passing excluded_route_paths replaces the middleware defaults, so custom,
        # interface, and MCP exclusions are merged with the defaults here.
        public_paths = ["/", "/health", "/info"]
        # The docs paths stay public unless the caller passed api_docs=False.
        if self._api_docs is not False:
            public_paths += ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"]
        interface_prefixes: List[str] = []
        if self.interfaces:
            interface_prefixes = [
                f"{interface.prefix}/*"
                for interface in self.interfaces
                if getattr(interface, "authenticates_own_requests", False) and getattr(interface, "prefix", None)
            ]
        # With mcp_auth set, the fastmcp provider owns authentication for the whole MCP
        # surface: the MCP path itself (the provider's RequireAuthMiddleware emits the
        # RFC 9728 challenge) and its OAuth/discovery routes, which browsers and connector
        # backends hit with no agno bearer. Exact paths only, derived from the provider --
        # a hand-typed wildcard here would silently un-authenticate unrelated routes.
        mcp_auth_paths: List[str] = []
        mcp_auth_provider = self._get_mcp_auth_provider()
        if mcp_auth_provider is not None:
            from agno.os.mcp_auth import mcp_auth_route_paths

            mcp_auth_paths = mcp_auth_route_paths(mcp_auth_provider)
            # The tool runner is part of that surface, so it is exempted on the same
            # terms: a client holding a provider-issued token would otherwise have it
            # decoded as an agno JWT here and rejected before reaching the route. The
            # route is not left open -- fastmcp verifies the token and the handler
            # refuses anything without a verified principal. Only under mcp_auth: with
            # no provider this middleware is the only credential check on that path.
            # A switched-off runner is not exempted: the path then has no route behind it.
            if self.mcp and (self.mcp_config is None or self.mcp_config.tool_run_endpoint):
                from agno.os.config import MCP_SERVER_TOOLS_PATH

                mcp_auth_paths.append(f"{MCP_SERVER_TOOLS_PATH}/*")
        # The Server Card is discovery before authentication: public by design, no secrets.
        server_card_paths: List[str] = []
        if self.mcp and (self.mcp_config is None or self.mcp_config.server_card):
            from agno.os.config import MCP_SERVER_CARD_PATH

            server_card_paths = [MCP_SERVER_CARD_PATH]
        excluded_routes = (self.authorization_config.excluded_route_paths or []) if self.authorization_config else []
        middleware_kwargs["excluded_route_paths"] = (
            public_paths + excluded_routes + interface_prefixes + mcp_auth_paths + server_card_paths
        )

        class _AppAuthMiddleware(AuthMiddleware):
            @staticmethod
            def _route_scope_mappings(scope_mappings: Optional[Dict[str, List[str]]]) -> Dict[str, List[str]]:
                return fastapi_app.state.scope_mappings

            def _set_scope_mappings(self, scope_mappings: Optional[Dict[str, List[str]]]) -> None:
                self.scope_mappings = self.service_account_scope_mappings = self._route_scope_mappings(scope_mappings)

        fastapi_app.add_middleware(_AppAuthMiddleware, **middleware_kwargs)

    def _component_scopes(self) -> Iterator[str]:
        """Named grants for registered components, including remote and factory-backed routes."""
        for kind in ("agents", "teams", "workflows"):
            for source in (self, self.registry):
                for component in getattr(source, kind, None) or ():
                    component_id = getattr(component, "id", None)
                    # A wildcard grants the entire resource type. Colons delimit scope segments.
                    if (
                        not isinstance(component_id, str)
                        or not component_id
                        or "*" in component_id
                        or ":" in component_id
                    ):
                        continue
                    yield f"{kind}:{component_id}:read"
                    yield f"{kind}:{component_id}:run"

    def _admin_api_routers(self) -> List[Any]:
        """The admin-API routers to mount, so there is never a manual ``include_router``.

        ``/authz`` (roles) mounts from the role store, which exists whenever authorization is on
        and the database can hold roles, so it always runs under authorization and stays
        admin-gated. ``/users`` (directory) mounts from the top-level
        ``AgentOS(user_directory=...)``, with or without authorization: it is admin-gated when
        authorization is on, and open on a no-auth OS (where every route is open and the roster is
        already writable via auto-provision), passed through as ``auth_enabled``."""
        routers: List[Any] = []
        # /users mounts whenever a directory is configured; the router gates on admin under
        # authorization and is open on a no-auth OS (every route is open there).
        served_directory = self.user_directory
        if self._authz_role_store is not None or served_directory is not None:
            from agno.os.authz.admin_router import get_roles_router, get_users_router

            if self._authz_role_store is not None:
                routers.append(get_roles_router(self._authz_role_store))
            if served_directory is not None:
                # /users mounts open only on a no-auth OS, where every route is open (the whole OS
                # serves anonymous callers, and the roster is already writable via auto-provision).
                # Whenever an auth middleware runs -- authorization on, a JWT key from the
                # environment, or a security key -- callers carry a verified identity and the gate
                # requires an admin. Keying this on ``self.authorization`` alone left the router open
                # to every signed token when a JWT key came from the environment with
                # authorization off: anonymous callers got 401, any token could disable anyone. The
                # roles router stays gated: it exists only with authorization on.
                routers.append(
                    get_users_router(
                        served_directory,
                        role_store=self._authz_role_store,
                        auth_enabled=self._auth_configured(),
                    )
                )
        return routers

    def _auth_configured(self) -> bool:
        """Whether an auth middleware runs on this OS: ``authorization`` is on, a JWT key comes from
        the environment, or a security key is set. The single definition both the middleware
        install and the ``/users`` gate read, so they cannot disagree about whether a caller has
        a verified identity."""
        security_key = self.settings.os_security_key if self.settings else None
        jwt_env_configured = bool(getenv("JWT_VERIFICATION_KEY") or getenv("JWT_JWKS_FILE"))
        return bool(self.authorization or jwt_env_configured or security_key)

    def _seed_authorization_provider(self, fastapi_app: FastAPI) -> None:
        """Seed ``app.state.authorization_provider`` (and ``authz_audit``) from the Authorization
        object, so the four choke points resolve the right enforcer.

        - the object composed a provider (its role store's, with the scope plane alongside under
          ``trust_token_scopes``, or the caller's override): use it.
        - none: leave the state unset; the resolver defaults to ScopeAuthorizationProvider
          (v2.7 behaviour), which is also what ``authorization=True`` means.
        """
        # Decision trail: the audit switch (Authorization(audit=...)) also
        # feeds the decision log (authz_decisions). Seeded even for plain scope RBAC, since the
        # default scope plane still records decisions.
        if self.audit is not None:
            fastapi_app.state.authz_audit = self.audit

        provider = self._authz_provider

        resolved_provider: Optional[AuthorizationProvider] = None
        if provider is not None:
            # A list/tuple of providers means "run several authz planes at once"
            # (e.g. token scopes for operators + a managed role store for end users):
            # compose them with an OR — a request is allowed if any plane allows it.
            # The provider used to be a typed pydantic field, which rejected anything that was not
            # an AuthorizationProvider instance at construction. It now travels as a plain
            # attribute, so check here: a class passed instead of an instance, a string, or a
            # list with a stray element would otherwise be seeded and fail on the first request.
            from agno.os.authz.provider import AuthorizationProvider as _Provider

            candidates = list(provider) if isinstance(provider, (list, tuple)) else [provider]
            for candidate in candidates:
                if not isinstance(candidate, _Provider):
                    if isinstance(candidate, type):
                        shown = f"the class {candidate.__name__} (pass an instance: {candidate.__name__}())"
                    elif isinstance(candidate, str):
                        shown = f"the string {candidate!r}"
                    else:
                        shown = f"a {type(candidate).__name__}"
                    raise ValueError(
                        "authorization_provider must be an AuthorizationProvider instance (or a list of them); "
                        f"got {shown}."
                    )
            if isinstance(provider, (list, tuple)):
                from agno.os.authz._composite import CompositeAuthorizationProvider

                resolved_provider = CompositeAuthorizationProvider(candidates)
            else:
                resolved_provider = provider

        if resolved_provider is not None:
            fastapi_app.state.authorization_provider = resolved_provider

        # The MCP tools run in a mounted sub-app whose ``request.app`` is NOT this app,
        # so everything the tool gate resolves off ``app.state`` (the provider, the audit
        # sink) must be mirrored onto it -- see _mirror_authz_state_to_mcp_app. Seeding
        # runs after the mount, so this is where the first mirror happens.
        self._mirror_authz_state_to_mcp_app(fastapi_app)

    def _resolve_user_directory(
        self, user_directory: Optional[Union[bool, "UserDirectory"]]
    ) -> Optional["UserDirectory"]:
        """Normalise the ``user_directory`` shorthand into a bound ``UserDirectory``.

        ``True`` means "build the UserDirectory on the OS db with JIT provisioning on", so a caller
        gets a working directory with zero store wiring. ``False`` / ``None`` means no directory.
        A ``UserDirectory`` is bound to the OS db (a store of its own is kept; one created without
        a db adopts the OS db) and refused if it still cannot persist.
        """
        if not user_directory:  # None or False
            return None
        from agno.os.authz.user_directory import UserDirectory

        if user_directory is True:
            user_directory = UserDirectory()
        elif not isinstance(user_directory, UserDirectory):
            raise TypeError(
                "AgentOS(user_directory=) takes True/False or a UserDirectory (from agno.os.authz); "
                f"got {type(user_directory).__name__}."
            )
        return user_directory._bind(self.db)

    def _apply_default_role(self) -> None:
        """Flag the role ``UserDirectory(default_role=...)`` names as the one a new user gets.

        The role lives in the role store, so this is where the two settings meet. With
        authorization off no role applies and the setting is ignored."""
        directory = self.user_directory
        role = directory.default_role if directory is not None else None
        if role is None or not self.authorization:
            return
        if self._authz_role_store is None:
            raise ValueError(
                f"UserDirectory(default_role={role!r}) names a role, and this AgentOS has no role store: "
                "roles need a SQLite or Postgres database, and an authorization_provider= decides without them."
            )
        self._authz_role_store._apply_directory_default(role)

    def _seed_user_directory(self, fastapi_app: FastAPI) -> None:
        """Seed the credential-less user directory onto ``app.state`` from
        ``AgentOS(user_directory=...)``.

        A PEER of the authorization provider (who the users are + the disabled kill-switch,
        not policy), so it is seeded independently of ``authorization_config`` -- a directory
        can be adopted with plain scope RBAC and no managed roles. The middleware, the
        WebSocket connect path and the MCP bridge all read these ``app.state`` fields to
        deny disabled users and (when auto_provision is on) create a row from token claims.
        """
        directory = self.user_directory
        user_store = directory  # the directory is the roster store
        if user_store is not None:
            # Change trail: the directory records its changes (user.created/disabled, ...) through
            # the Authorization object's audit sink, so one switch covers both trails.
            user_store._attach_audit(self.audit)
        fastapi_app.state.user_store = user_store
        fastapi_app.state.user_auto_provision = directory.auto_provision if directory is not None else False
        fastapi_app.state.user_email_claim = directory.email_claim if directory is not None else "email"
        fastapi_app.state.user_name_claim = directory.name_claim if directory is not None else "name"
        fastapi_app.state.user_directory_fail_closed = directory.fail_closed if directory is not None else False
        # The managed role store comes from authorization (it wires roles as a provider, and hands
        # the store over for provisioning and the /authz API). This is what the provisioning choke
        # points read to grant the default role on first login, and the signal for whether managed
        # roles / the /authz API are active. A directory with no role store is a pure roster.
        fastapi_app.state.role_store = self._authz_role_store

    def get_routes(self) -> List[Any]:
        """Retrieve all routes from the FastAPI app.

        Returns:
            List[Any]: List of routes included in the FastAPI app.
        """
        app = self.get_app()

        return flatten_routes(app.routes)

    def _add_router(self, fastapi_app: FastAPI, router: APIRouter) -> None:
        """Add a router to the FastAPI app, avoiding route conflicts.

        Args:
            router: The APIRouter to add
        """

        def include(added_router: APIRouter) -> None:
            start = len(fastapi_app.routes)
            fastapi_app.include_router(added_router)
            for route in fastapi_app.routes[start:]:
                setattr(route, "_agno_framework_route", True)

        conflicts = find_conflicting_routes(fastapi_app, router)
        conflicting_routes = [conflict["route"] for conflict in conflicts]

        if conflicts and self._app_set:
            if self.on_route_conflict == "preserve_base_app":
                # Skip conflicting AgentOS routes, prefer user's existing routes
                for conflict in conflicts:
                    methods_str = ", ".join(conflict["methods"])  # type: ignore
                    log_debug(
                        f"Skipping conflicting AgentOS route: {methods_str} {conflict['path']} - "
                        f"Using existing custom route instead"
                    )

                # Create a new router without the conflicting routes
                filtered_router = APIRouter()
                for route in router.routes:
                    if route not in conflicting_routes:
                        filtered_router.routes.append(route)

                # Use the filtered router if it has any routes left
                if filtered_router.routes:
                    include(filtered_router)

            elif self.on_route_conflict == "preserve_agentos":
                # Log warnings but still add all routes (AgentOS routes will override)
                for conflict in conflicts:
                    methods_str = ", ".join(conflict["methods"])  # type: ignore
                    log_warning(
                        f"Route conflict detected: {methods_str} {conflict['path']} - "
                        f"AgentOS route will override existing custom route"
                    )

                # Remove conflicting routes
                for route in fastapi_app.routes:
                    for conflict in conflicts:
                        if isinstance(route, APIRoute):
                            if route.path == conflict["path"] and list(route.methods) == list(conflict["methods"]):  # type: ignore
                                fastapi_app.routes.pop(fastapi_app.routes.index(route))

                include(router)

            elif self.on_route_conflict == "error":
                conflicting_paths = [conflict["path"] for conflict in conflicts]
                raise ValueError(f"Route conflict detected: {conflicting_paths}")

        else:
            # No conflicts, add router normally
            include(router)

    def _get_telemetry_data(self) -> Dict[str, Any]:
        """Get the telemetry data for the OS"""
        agent_ids = []
        team_ids = []
        workflow_ids = []
        for agent in self.agents or []:
            agent_ids.append(agent.id)
        for team in self.teams or []:
            team_ids.append(team.id)
        for workflow in self.workflows or []:
            workflow_ids.append(workflow.id)
        return {
            "agents": agent_ids,
            "teams": team_ids,
            "workflows": workflow_ids,
            "interfaces": [interface.type for interface in self.interfaces] if self.interfaces else None,
        }

    def _auto_discover_media_storage(self) -> None:
        """Fall back to the first media storage configured on an agent, team or workflow.

        Media offload is configured per agent/team/workflow, so AgentOS itself is usually left
        without a backend. Mirrors how tracing falls back to the first available database.
        """
        if self.media_storage is not None:
            return

        # Collected rather than short-circuited so a mixed tree can be reported.
        found = [
            entity.media_storage
            for group in (self._agents, self._teams, self._workflows)
            for entity in group
            if entity.media_storage
        ]
        if not found:
            return

        self.media_storage = found[0]
        # Compared on backend and bucket so two equivalent instances do not read as a conflict.
        identities = {(getattr(storage, "backend_name", None), getattr(storage, "bucket", None)) for storage in found}
        if len(identities) > 1:
            log_warning(
                "Multiple media storage backends found across the agent tree, serving media with "
                f"{type(self.media_storage).__name__}. Set media_storage on AgentOS to choose explicitly."
            )
        else:
            log_debug(f"Media storage auto-discovered from the agent tree: {type(self.media_storage).__name__}")

    def _auto_discover_databases(self) -> None:
        """Auto-discover and initialize the databases used by all contextual agents, teams and workflows."""

        dbs: Dict[str, List[Union[BaseDb, AsyncBaseDb, RemoteDb]]] = {}
        knowledge_dbs: Dict[
            str, List[Union[BaseDb, AsyncBaseDb, RemoteDb]]
        ] = {}  # Track databases specifically used for knowledge

        for entry in self.agents or []:
            if isinstance(entry, AgentFactory):
                if entry.db:
                    self._register_db_with_validation(dbs, entry.db)
            elif isinstance(entry, Agent):
                if entry.db:
                    self._register_db_with_validation(dbs, entry.db)
                agent_contents_db = getattr(entry.knowledge, "contents_db", None) if entry.knowledge else None
                if agent_contents_db:
                    self._register_db_with_validation(knowledge_dbs, agent_contents_db)
            else:
                # External framework agents (BaseExternalAgent / AgentProtocol)
                agent_db = getattr(entry, "db", None)
                if agent_db:
                    self._register_db_with_validation(dbs, agent_db)

        for team_entry in self.teams or []:
            if isinstance(team_entry, TeamFactory):
                if team_entry.db:
                    self._register_db_with_validation(dbs, team_entry.db)
            elif isinstance(team_entry, Team):
                if team_entry.db:
                    self._register_db_with_validation(dbs, team_entry.db)
                team_contents_db = getattr(team_entry.knowledge, "contents_db", None) if team_entry.knowledge else None
                if team_contents_db:
                    self._register_db_with_validation(knowledge_dbs, team_contents_db)

        for wf_entry in self.workflows or []:
            if isinstance(wf_entry, WorkflowFactory):
                if wf_entry.db:
                    self._register_db_with_validation(dbs, wf_entry.db)
            elif isinstance(wf_entry, Workflow):
                if wf_entry.db:
                    self._register_db_with_validation(dbs, wf_entry.db)

        for knowledge_base in self.knowledge or []:
            if knowledge_base.contents_db:
                self._register_db_with_validation(knowledge_dbs, knowledge_base.contents_db)

        for interface in self.interfaces or []:
            agent_db = getattr(interface.agent, "db", None)
            if agent_db:
                self._register_db_with_validation(dbs, agent_db)
            elif interface.team and interface.team.db:
                self._register_db_with_validation(dbs, interface.team.db)

        # Register AgentOS db if provided
        if self.db is not None:
            self._register_db_with_validation(dbs, self.db)

        self.dbs = dbs
        self.knowledge_dbs = knowledge_dbs

        # Initialize all discovered databases
        if self.auto_provision_dbs:
            self._pending_async_db_init = True

    def _initialize_sync_databases(self) -> None:
        """Initialize sync databases."""
        from itertools import chain

        unique_dbs = list(
            {
                id(db): db
                for db in chain(
                    chain.from_iterable(self.dbs.values()), chain.from_iterable(self.knowledge_dbs.values())
                )
            }.values()
        )

        for db in unique_dbs:
            if isinstance(db, AsyncBaseDb):
                continue  # Skip async dbs

            try:
                if hasattr(db, "_create_all_tables") and callable(db._create_all_tables):
                    db._create_all_tables()
                    log_info(f"Database ready: {db.__class__.__name__} id={db.id}")
            except Exception as e:
                log_warning(f"Failed to initialize {db.__class__.__name__} (id: {db.id}): {str(e)}")

    async def _initialize_async_databases(self) -> None:
        """Initialize async databases."""

        from itertools import chain

        unique_dbs = list(
            {
                id(db): db
                for db in chain(
                    chain.from_iterable(self.dbs.values()), chain.from_iterable(self.knowledge_dbs.values())
                )
            }.values()
        )

        for db in unique_dbs:
            if not isinstance(db, AsyncBaseDb):
                continue  # Skip sync dbs

            try:
                if hasattr(db, "_create_all_tables") and callable(db._create_all_tables):
                    await db._create_all_tables()
                    log_info(f"Database ready: {db.__class__.__name__} id={db.id}")
            except Exception as e:
                log_warning(f"Failed to initialize async {db.__class__.__name__} (id: {db.id}): {str(e)}")

    async def _close_databases(self) -> None:
        """Close all database connections and release connection pools."""
        from itertools import chain

        if not hasattr(self, "dbs") or not hasattr(self, "knowledge_dbs"):
            return

        unique_dbs = list(
            {
                id(db): db
                for db in chain(
                    chain.from_iterable(self.dbs.values()),
                    chain.from_iterable(self.knowledge_dbs.values()),
                    [self._company_db] if self._company_db is not None else [],
                )
            }.values()
        )

        for db in unique_dbs:
            try:
                if hasattr(db, "close") and callable(db.close):
                    if isinstance(db, AsyncBaseDb):
                        await db.close()
                    else:
                        db.close()
            except Exception as e:
                log_warning(f"Failed to close {db.__class__.__name__} (id: {db.id}): {str(e)}")

    def _get_db_table_names(self, db: BaseDb) -> Dict[str, str]:
        """Get the table names for a database"""
        table_names = {
            "session_table_name": db.session_table_name,
            "memory_table_name": db.memory_table_name,
            "learnings_table_name": db.learnings_table_name,
            "metrics_table_name": db.metrics_table_name,
            "evals_table_name": db.eval_table_name,
            "knowledge_table_name": db.knowledge_table_name,
        }
        return {k: v for k, v in table_names.items() if v is not None}

    def _register_db_with_validation(
        self,
        registered_dbs: Dict[str, List[Union[BaseDb, AsyncBaseDb, RemoteDb]]],
        db: Union[BaseDb, AsyncBaseDb, RemoteDb],
    ) -> None:
        """Register a database in the contextual OS after validating it is not conflicting with registered databases"""
        if db.id in registered_dbs:
            registered_dbs[db.id].append(db)
        else:
            registered_dbs[db.id] = [db]

    def _page_collections(self) -> Iterator[Knowledge]:
        for knowledge in self.knowledge_instances:
            if isinstance(knowledge, Knowledge) and knowledge.page_store is not None:
                yield knowledge

    def _auto_discover_knowledge_instances(self) -> None:
        """Auto-discover the knowledge instances used by all contextual agents, teams and workflows."""
        seen_instances: set[int] = set()  # Track by object identity
        knowledge_instances: List[Union[Knowledge, RemoteKnowledge]] = []

        def _add_knowledge_if_not_duplicate(knowledge: Any) -> None:
            """Add knowledge instance if it's not already in the list (by object identity)."""
            # Only handle Knowledge and RemoteKnowledge instances that have contents_db
            contents_db = getattr(knowledge, "contents_db", None)
            if not contents_db:
                return
            # Deduplicate by object identity to allow multiple knowledge instances with the same contents_db
            if id(knowledge) in seen_instances:
                return
            seen_instances.add(id(knowledge))
            # Only append if it's a Knowledge or RemoteKnowledge instance
            if isinstance(knowledge, (Knowledge, RemoteKnowledge)):
                knowledge_instances.append(knowledge)

        for agent in self._agents:
            if agent.knowledge:
                _add_knowledge_if_not_duplicate(agent.knowledge)

        for team in self._teams:
            if team.knowledge:
                _add_knowledge_if_not_duplicate(team.knowledge)

        for knowledge_base in self.knowledge or []:
            _add_knowledge_if_not_duplicate(knowledge_base)

        if self.registry is not None:
            for knowledge_base in self.registry.knowledge or []:
                # Only user-declared registry knowledge feeds the routes.
                # Syncs mirror member- and step-owned knowledge into the
                # registry for name resolution; that is not a grant of
                # route-level exposure -- and the registry, not this OS, keeps
                # the provenance, so a mirror by another AgentOS sharing the
                # registry is excluded here too. Everything not mirrored the
                # user registered, whether at construction or after (resync
                # picks it up).
                if self.registry.knowledge_is_mirrored(knowledge_base):
                    continue
                _add_knowledge_if_not_duplicate(knowledge_base)

        self.knowledge_instances = knowledge_instances

        # Validate that all knowledge instances have unique names
        # Duplicate names cause content isolation issues since linked_to uses the name
        self._validate_knowledge_instance_names()
        if self._knowledge_workflow is not None:
            from agno.os.manager.knowledge import bind_knowledge

            bind_knowledge(self)

    def _validate_knowledge_instance_names(self) -> None:
        """Validate that all knowledge instances have unique names.

        Raises:
            ValueError: If duplicate knowledge instance names are detected.
        """
        # Track seen combinations of (name, db_id, table) to detect true duplicates
        # Same name is OK if using different contents_db or different table
        seen_combinations: dict[tuple[str, str, str], str] = {}  # (name, db_id, table) -> description
        duplicates: list[str] = []

        for knowledge in self.knowledge_instances:
            contents_db = getattr(knowledge, "contents_db", None)
            if not contents_db:
                continue

            db_id = getattr(contents_db, "id", None)
            if not db_id:
                continue

            # Get the name (with fallback)
            knowledge_name = getattr(knowledge, "name", None) or f"knowledge_{db_id}"
            table_name = getattr(contents_db, "knowledge_table_name", None) or "unknown"

            # Create unique key based on name + db + table
            key = (knowledge_name, db_id, table_name)

            if key in seen_combinations:
                duplicates.append(f"'{knowledge_name}' in table '{table_name}'")
            else:
                seen_combinations[key] = table_name

        if duplicates:
            unique_duplicates = list(set(duplicates))
            error_msg = (
                f"Duplicate knowledge instances detected:\n"
                f"  {', '.join(unique_duplicates)}\n\n"
                "Each knowledge instance must have a unique combination of (knowledgename, database, table). "
                "To fix this, give each knowledge instance a unique `name` parameter."
            )
            log_error(error_msg)
            raise ValueError(error_msg)

    def _get_session_config(self) -> SessionConfig:
        session_config = self.config.session if self.config and self.config.session else SessionConfig()

        if session_config.dbs is None:
            session_config.dbs = []

        dbs_with_specific_config = [db.db_id for db in session_config.dbs]
        for db_id, dbs in self.dbs.items():
            if db_id not in dbs_with_specific_config:
                # Collect unique table names from all databases with the same id
                unique_tables = list({db.session_table_name for db in dbs if db.session_table_name is not None})
                session_config.dbs.append(
                    DatabaseConfig(
                        db_id=db_id,
                        domain_config=SessionDomainConfig(display_name=db_id),
                        tables=unique_tables,
                    )
                )

        return session_config

    def _get_memory_config(self) -> MemoryConfig:
        memory_config = self.config.memory if self.config and self.config.memory else MemoryConfig()

        if memory_config.dbs is None:
            memory_config.dbs = []

        dbs_with_specific_config = [db.db_id for db in memory_config.dbs]

        for db_id, dbs in self.dbs.items():
            if db_id not in dbs_with_specific_config:
                # Collect unique table names from all databases with the same id
                unique_tables = list({db.memory_table_name for db in dbs if db.memory_table_name is not None})
                memory_config.dbs.append(
                    DatabaseConfig(
                        db_id=db_id,
                        domain_config=MemoryDomainConfig(display_name=db_id),
                        tables=unique_tables,
                    )
                )

        return memory_config

    def _get_company_config(self) -> Optional[CompanySectionConfig]:
        if self.company is None or self._company_db is None:
            return None
        company_config = (
            CompanySectionConfig(
                display_name=self.config.company.display_name,
                dbs=[entry.model_copy(deep=True) for entry in self.config.company.dbs],
            )
            if self.config and self.config.company
            else CompanySectionConfig()
        )
        db = self._company_db
        configured = next((item for item in company_config.dbs if item.db_id == db.id), None)
        company_config.dbs = [
            DatabaseConfig(
                db_id=db.id,
                domain_config=configured.domain_config if configured else CompanyDomainConfig(display_name=db.id),
                tables=[db.goals_table_name, db.projects_table_name, db.tasks_table_name, db.sources_table_name],
            )
        ]
        from agno.company.routines import routine_skill_choices
        from agno.os.config import RoutineSkillConfig

        company_config.routine_skills = [
            RoutineSkillConfig(name=name, description=description) for name, description in routine_skill_choices()
        ]
        return company_config

    def _get_learning_config(self) -> LearningConfig:
        learning_config = self.config.learning if self.config and self.config.learning else LearningConfig()

        if learning_config.dbs is None:
            learning_config.dbs = []

        dbs_with_specific_config = [db.db_id for db in learning_config.dbs]

        for db_id, dbs in self.dbs.items():
            if db_id not in dbs_with_specific_config:
                # Collect unique table names from all databases with the same id
                unique_tables = list({db.learnings_table_name for db in dbs if db.learnings_table_name is not None})
                learning_config.dbs.append(
                    DatabaseConfig(
                        db_id=db_id,
                        domain_config=LearningDomainConfig(display_name=db_id),
                        tables=unique_tables,
                    )
                )

        return learning_config

    def _get_filesystem_config(
        self, user_id: Optional[str] = None, agents: Optional[List[Any]] = None
    ) -> "FileSystemConfig":
        from agno.fs import InvalidPathError
        from agno.fs._reserved import is_reserved
        from agno.os.routers.filesystem.utils import _filesystem_key, _listed_filesystem_ids
        from agno.os.schema import FileSystemAgent, FileSystemConfig, FileSystemNamespace, _extract_filesystem

        namespaces: Dict[tuple, FileSystemNamespace] = {}

        def describe(filesystem: Any, agent: Optional[Agent] = None, company: bool = False) -> FileSystemNamespace:
            """The entry of one store: every filesystem on one backend and namespace joins it."""
            summary = _extract_filesystem(filesystem, agent, user_id=user_id)
            key = _filesystem_key(filesystem, summary.namespace)
            namespace_config = namespaces.get(key)
            if namespace_config is None:
                namespace_config = namespaces[key] = FileSystemNamespace(
                    **summary.model_dump(), id=summary.namespace, declared=agent is None and not company, agents=[]
                )
            namespace_config.company = namespace_config.company or company
            namespace_config.declared = namespace_config.declared or (agent is None and not company)
            return namespace_config

        # The Company filesystem is listed when Company is on. It needs no agent, and it is first
        # so a declaration of the same store does not describe it.
        company_store = self._company_filesystem()
        if company_store is not None:
            describe(company_store, company=True)

        # Declared filesystems stand without an agent too; an agent
        # holding the same store is linked to the same entry below.
        for filesystem in self._served_filesystems():
            if any(name != "user_id" for name in filesystem._placeholders):
                # Only an agent holding the store fills {agent_id} or {team_id}.
                continue
            try:
                describe(filesystem)
            except InvalidPathError:
                # The caller's identity cannot be part of a namespace: the store is not theirs to browse.
                continue

        # ``agents`` is the caller's roster when /config filters by access; the
        # filesystem section must not describe agents the caller cannot see.
        roster = [
            entry
            for entry in (self.agents if agents is None else agents) or []
            if isinstance(entry, Agent) and entry.id
        ]
        # The first agent by id describes a store that several agents hold, as on the /filesystem routes.
        for entry in sorted(roster, key=lambda agent: str(agent.id)):
            for filesystem, read_only in entry.filesystems:
                view = filesystem.resolve(user_id=user_id, agent_id=entry.id)
                if not filesystem.user_scoped and is_reserved(view.backend, view.namespace):
                    # The agent is refused this namespace, so it holds nothing there.
                    continue
                namespace_config = describe(filesystem, entry)
                linked_agent = next((agent for agent in namespace_config.agents if agent.id == entry.id), None)
                if linked_agent is None:
                    namespace_config.agents.append(
                        FileSystemAgent(id=entry.id, access="read_only" if read_only else "full")
                    )
                elif not read_only:
                    # A writable attachment takes precedence over a read-only one on the same store.
                    linked_agent.access = "full"

        # The /filesystem routes take their ids from the same function.
        ids = _listed_filesystem_ids(self, user_id, roster)
        for key, namespace_config in namespaces.items():
            namespace_config.id = ids[key]
            namespace_config.agents.sort(key=lambda agent: agent.id)

        return FileSystemConfig(
            enabled=bool(namespaces),
            namespaces=sorted(
                namespaces.values(),
                key=lambda namespace_config: (
                    namespace_config.backend_type,
                    namespace_config.db_id or "",
                    namespace_config.namespace,
                    namespace_config.id,
                    [agent.id for agent in namespace_config.agents],
                ),
            ),
        )

    def _get_knowledge_config(self) -> KnowledgeConfig:
        knowledge_config = self.config.knowledge if self.config and self.config.knowledge else KnowledgeConfig()

        if knowledge_config.dbs is None:
            knowledge_config.dbs = []
        if knowledge_config.knowledge_instances is None:
            knowledge_config.knowledge_instances = []

        # Track seen knowledge IDs to deduplicate
        seen_knowledge_ids: set[str] = set()
        # Collect db_id → table_names from knowledge instances for building dbs below
        discovered_db_tables: Dict[str, set] = {}

        # Build flat list of knowledge instances
        for knowledge in self.knowledge_instances:
            contents_db = getattr(knowledge, "contents_db", None)
            if not contents_db:
                continue

            db_id = getattr(contents_db, "id", None)
            if not db_id:
                continue

            table_name = getattr(contents_db, "knowledge_table_name", None) or "unknown"
            knowledge_name = getattr(knowledge, "name", None) or f"knowledge_{db_id}"
            knowledge_id = _generate_knowledge_id(knowledge_name, db_id, table_name)

            # Collect table names per db_id for building dbs list
            if db_id not in discovered_db_tables:
                discovered_db_tables[db_id] = set()
            discovered_db_tables[db_id].add(table_name)

            # Skip if already processed (deduplicate by knowledge_id)
            if knowledge_id in seen_knowledge_ids:
                continue
            seen_knowledge_ids.add(knowledge_id)

            instance_config = KnowledgeInstanceConfig(
                id=knowledge_id,
                name=knowledge_name,
                description=getattr(knowledge, "description", None),
                db_id=db_id,
                table=table_name,
            )
            knowledge_config.knowledge_instances.append(instance_config)

        # Build KnowledgeDatabaseConfig for each db with its tables (as strings)
        dbs_with_specific_config = [db.db_id for db in knowledge_config.dbs]

        for db_id, table_names in discovered_db_tables.items():
            if db_id not in dbs_with_specific_config:
                knowledge_config.dbs.append(
                    KnowledgeDatabaseConfig(
                        db_id=db_id,
                        domain_config=KnowledgeDomainConfig(display_name=db_id),
                        tables=list(table_names),
                    )
                )

        return knowledge_config

    def _get_metrics_config(self) -> MetricsConfig:
        metrics_config = self.config.metrics if self.config and self.config.metrics else MetricsConfig()

        if metrics_config.dbs is None:
            metrics_config.dbs = []

        dbs_with_specific_config = [db.db_id for db in metrics_config.dbs]

        for db_id, dbs in self.dbs.items():
            if db_id not in dbs_with_specific_config:
                # Collect unique table names from all databases with the same id
                unique_tables = list(
                    dict.fromkeys(
                        table_name
                        for db in dbs
                        for table_name in (
                            # One table per metrics store, the one every number is built from
                            db.component_metrics_table_name
                            if has_metrics_lock_row(db) or isinstance(db, RemoteDb)
                            else db.metrics_table_name,
                        )
                        if table_name is not None
                    )
                )
                metrics_config.dbs.append(
                    DatabaseConfig(
                        db_id=db_id,
                        domain_config=MetricsDomainConfig(display_name=db_id),
                        tables=unique_tables,
                    )
                )

        return metrics_config

    def _get_evals_config(self) -> EvalsConfig:
        evals_config = self.config.evals if self.config and self.config.evals else EvalsConfig()

        if evals_config.dbs is None:
            evals_config.dbs = []

        dbs_with_specific_config = [db.db_id for db in evals_config.dbs]

        for db_id, dbs in self.dbs.items():
            if db_id not in dbs_with_specific_config:
                # Collect unique table names from all databases with the same id
                unique_tables = list({db.eval_table_name for db in dbs if db.eval_table_name is not None})
                evals_config.dbs.append(
                    DatabaseConfig(
                        db_id=db_id,
                        domain_config=EvalsDomainConfig(display_name=db_id),
                        tables=unique_tables,
                    )
                )

        return evals_config

    def _get_traces_config(self) -> TracesConfig:
        traces_config = self.config.traces if self.config and self.config.traces else TracesConfig()

        if traces_config.dbs is None:
            traces_config.dbs = []

        dbs_with_specific_config = [db.db_id for db in traces_config.dbs]

        # If AgentOS db is explicitly set, only use that database for traces
        if self.db is not None:
            if self.db.id not in dbs_with_specific_config:
                traces_config.dbs.append(
                    DatabaseConfig(
                        db_id=self.db.id,
                        domain_config=TracesDomainConfig(display_name=self.db.id),
                    )
                )
        else:
            # Fall back to all discovered databases
            for db_id in self.dbs.keys():
                if db_id not in dbs_with_specific_config:
                    traces_config.dbs.append(
                        DatabaseConfig(
                            db_id=db_id,
                            domain_config=TracesDomainConfig(display_name=db_id),
                        )
                    )

        return traces_config

    def serve(
        self,
        app: Union[str, FastAPI],
        *,
        host: str = "localhost",
        port: int = 7777,
        reload: bool = False,
        reload_includes: Optional[List[str]] = None,
        reload_excludes: Optional[List[str]] = None,
        workers: Optional[int] = None,
        access_log: bool = False,
        **kwargs,
    ):
        import uvicorn

        host = getenv("AGENT_OS_HOST", host)
        env_port = getenv("AGENT_OS_PORT")
        if env_port is not None:
            port = int(env_port)

        if getenv("AGNO_API_RUNTIME", "").lower() == "stg":
            public_endpoint = "https://os-stg.agno.com/"
        else:
            public_endpoint = "https://os.agno.com/"

        # Create a terminal panel to announce OS initialization and provide useful info
        from rich.align import Align
        from rich.console import Console, Group
        from rich.text import Text

        panel_group = [
            Align.center(f"[bold cyan]{public_endpoint}[/bold cyan]"),
            Align.center(f"\n\n[bold dark_orange]OS running on:[/bold dark_orange] http://{host}:{port}"),
        ]
        if self.mcp:
            mcp_endpoint = self.mcp_config.server_card_url if self.mcp_config is not None else None
            if mcp_endpoint is None:
                mcp_path = self.mcp_config.path if self.mcp_config is not None else "/mcp"
                if self.mcp_config is not None and host == self.mcp_config.root_host:
                    mcp_path = "/"
                endpoint_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
                scheme = "https" if kwargs.get("ssl_certfile") else "http"
                root_path = (kwargs.get("root_path") or "").rstrip("/")
                mcp_endpoint = f"{scheme}://{endpoint_host}:{port}{root_path}{mcp_path}"
            panel_group.append(Align.center(Text.assemble(("MCP endpoint: ", "bold dark_orange"), mcp_endpoint)))
        if self.authorization:
            panel_group.append(
                Align.center("\n\n[bold chartreuse3]:lock: JWT Authorization Enabled[/bold chartreuse3]")
            )
        elif bool(self.settings.os_security_key):
            panel_group.append(Align.center("\n\n[bold chartreuse3]:lock: Security Key Enabled[/bold chartreuse3]"))

        console = Console()
        console.print(
            Panel(
                Group(*panel_group),
                title="AgentOS",
                expand=False,
                border_style="dark_orange",
                box=box.DOUBLE_EDGE,
                padding=(2, 2),
            )
        )

        # Adding *.yaml to reload_includes to reload the app when the yaml config file changes.
        if reload and reload_includes is not None:
            reload_includes = ["*.yaml", "*.yml"]

        uvicorn.run(
            app=app,
            host=host,
            port=port,
            reload=reload,
            reload_includes=reload_includes,
            reload_excludes=reload_excludes,
            workers=workers,
            access_log=access_log,
            lifespan="on",
            **kwargs,
        )
