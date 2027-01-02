import asyncio
import json
from os import getenv
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
    WebSocket,
)

from agno import __version__ as agno_version
from agno.agent.factory import AgentFactory
from agno.exceptions import RemoteServerUnavailableError
from agno.os.auth import (
    aprovision_user_with_default_role,
    get_authentication_dependency,
    get_effective_auth_mode,
    validate_websocket_token,
    verify_websocket_service_account,
)
from agno.os.managers import websocket_manager
from agno.os.middleware.jwt import _VERIFIED_API_JWT, JWTValidator, is_reserved_principal, resolve_expected_audience
from agno.os.middleware.user_scope import (
    INSUFFICIENT_PERMISSIONS_WS_RECONNECT,
    WORKFLOW_ID_REQUIRED_RECONNECT,
    get_scoped_user_id,
)
from agno.os.routers.workflows.router import (
    WebSocketAuthContext,
    handle_workflow_continue_via_websocket,
    handle_workflow_subscription,
    handle_workflow_via_websocket,
)
from agno.os.schema import (
    AgentSummaryResponse,
    AuditStatus,
    AuthorizationReport,
    BadRequestResponse,
    ConfigResponse,
    FeatureStatus,
    InfoResponse,
    InterfaceResponse,
    InternalServerErrorResponse,
    KnowledgeReport,
    McpInfo,
    MediaStorageStatus,
    Model,
    NotFoundResponse,
    PublicStatus,
    QueueCapabilities,
    TeamSummaryResponse,
    TracesReport,
    UnauthenticatedResponse,
    UserDirectoryStatus,
    ValidationErrorResponse,
    WorkflowSummaryResponse,
    _extract_model,
)
from agno.os.scopes import (
    AgentOSScope,
    get_default_scope_mappings,
    get_required_scopes_for_route,
    restrict_scope_claims,
)
from agno.os.service_accounts import TOKEN_PREFIX as SERVICE_ACCOUNT_TOKEN_PREFIX
from agno.os.service_accounts import VerificationStatus
from agno.os.settings import AgnoAPISettings
from agno.os.utils import resolve_ws_jwt_config
from agno.registry._reserved import _listed
from agno.team.factory import TeamFactory
from agno.utils.log import logger

if TYPE_CHECKING:
    from agno.os.app import AgentOS


def get_base_router(
    os: "AgentOS",
    settings: AgnoAPISettings = AgnoAPISettings(),
) -> APIRouter:
    """
    Create the base FastAPI router with comprehensive OpenAPI documentation.

    This router provides endpoints for:
    - Core system operations (config)
    - Agent management and execution
    - Team collaboration and coordination
    - Workflow automation and orchestration

    All endpoints include detailed documentation, examples, and proper error handling.
    """
    router = APIRouter(
        dependencies=[Depends(get_authentication_dependency(settings))],
        responses={
            400: {"description": "Bad Request", "model": BadRequestResponse},
            401: {"description": "Unauthorized", "model": UnauthenticatedResponse},
            404: {"description": "Not Found", "model": NotFoundResponse},
            422: {"description": "Validation Error", "model": ValidationErrorResponse},
            500: {"description": "Internal Server Error", "model": InternalServerErrorResponse},
        },
    )

    # -- Main Routes ---
    @router.get(
        "/config",
        response_model=ConfigResponse,
        response_model_exclude_none=True,
        tags=["Core"],
        operation_id="get_config",
        summary="Get OS Configuration",
        description=(
            "Retrieve the complete configuration of the AgentOS instance, including:\n\n"
            "- Available models and databases\n"
            "- Registered agents, teams, and workflows\n"
            "- Chat, session, memory, knowledge, and evaluation configurations\n"
            "- Available interfaces and their routes\n"
            "- How requests are authenticated and authorized (detail for administrators only)\n"
            "- Which optional features are running"
        ),
        responses={
            200: {
                "description": "OS configuration retrieved successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "id": "demo",
                            "description": "Example AgentOS configuration",
                            "available_models": [
                                {"id": "gpt-4", "provider": "openai"},
                                {"id": "claude-3-sonnet", "provider": "anthropic"},
                            ],
                            "databases": ["9c884dc4-9066-448c-9074-ef49ec7eb73c"],
                            "session": {
                                "dbs": [
                                    {
                                        "db_id": "9c884dc4-9066-448c-9074-ef49ec7eb73c",
                                        "domain_config": {"display_name": "Sessions"},
                                    }
                                ]
                            },
                            "metrics": {
                                "dbs": [
                                    {
                                        "db_id": "9c884dc4-9066-448c-9074-ef49ec7eb73c",
                                        "domain_config": {"display_name": "Metrics"},
                                    }
                                ]
                            },
                            "memory": {
                                "dbs": [
                                    {
                                        "db_id": "9c884dc4-9066-448c-9074-ef49ec7eb73c",
                                        "domain_config": {"display_name": "Memory"},
                                    }
                                ]
                            },
                            "knowledge": {
                                "dbs": [
                                    {
                                        "db_id": "9c884dc4-9066-448c-9074-ef49ec7eb73c",
                                        "domain_config": {"display_name": "Knowledge"},
                                    }
                                ]
                            },
                            "evals": {
                                "dbs": [
                                    {
                                        "db_id": "9c884dc4-9066-448c-9074-ef49ec7eb73c",
                                        "domain_config": {"display_name": "Evals"},
                                    }
                                ]
                            },
                            "agents": [
                                {
                                    "id": "main-agent",
                                    "name": "Main Agent",
                                    "db_id": "9c884dc4-9066-448c-9074-ef49ec7eb73c",
                                }
                            ],
                            "teams": [],
                            "workflows": [],
                            "interfaces": [],
                        }
                    }
                },
            }
        },
    )
    async def config(request: Request, response: Response) -> ConfigResponse:
        # The component lists and the authorization detail both depend on who is asking.
        response.headers["Vary"] = "Authorization"
        is_admin = await _caller_is_admin(os, request)
        agents_in_scope = _listed(os.agents)
        teams_in_scope = list(os.teams or [])
        workflows_in_scope = list(os.workflows or [])
        if getattr(request.state, "authorization_enabled", False):
            # The roster is filtered by the same provider the list routes use: config:read
            # admits the caller to the OS description, not to every component's name and
            # description. A caller granted one agent sees that agent here, as on /agents.
            from agno.os.auth import afilter_resources_by_access

            agents_in_scope = await afilter_resources_by_access(request, agents_in_scope, "agents")
            teams_in_scope = await afilter_resources_by_access(request, teams_in_scope, "teams")
            workflows_in_scope = await afilter_resources_by_access(request, workflows_in_scope, "workflows")
        try:
            agent_summaries = [AgentSummaryResponse.from_agent(a) for a in agents_in_scope]
            team_summaries = [TeamSummaryResponse.from_team(t) for t in teams_in_scope]
            workflow_summaries = [WorkflowSummaryResponse.from_workflow(w) for w in workflows_in_scope]
        except RemoteServerUnavailableError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to fetch config from remote AgentOS: {e}",
            )

        return ConfigResponse(
            os_id=os.id or "Unnamed OS",
            name=os.name,
            description=os.description,
            available_models=_collect_unique_models(os),
            os_database=os.db.id if os.db else None,
            databases=list({db.id for db_id, dbs in os.dbs.items() for db in dbs}),
            chat=os.config.chat if os.config else None,
            manifest=os.config.manifest if os.config else None,
            session=os._get_session_config(),
            memory=os._get_memory_config(),
            learning=os._get_learning_config(),
            company=os._get_company_config(),
            filesystem=os._get_filesystem_config(
                user_id=get_scoped_user_id(request) or getattr(request.state, "user_id", None),
                agents=agents_in_scope,
            ),
            knowledge=await _knowledge_with_actions(os),
            evals=os._get_evals_config(),
            metrics=os._get_metrics_config(),
            agents=agent_summaries,
            teams=team_summaries,
            workflows=workflow_summaries,
            traces=TracesReport(**os._get_traces_config().model_dump(), enabled=_agno_tracing_is_active()),
            queue=QueueCapabilities(
                durable=bool(os.queue is not None and os.queue.durable),
                queue_per_session=bool(
                    os.queue is not None
                    and os.queue.durable
                    and getattr(
                        getattr(request.app.state, "queue_worker", None),
                        "queue_per_session",
                        os.queue.queue_per_session,
                    )
                ),
                cross_container=_cross_container(),
            ),
            authorization=await _authorization_report(os, request, is_admin),
            **_feature_blocks(os, request, is_admin),
            interfaces=[
                InterfaceResponse(type=interface.type, version=interface.version, route=interface.prefix)
                for interface in os.interfaces
            ],
        )

    return router


async def _caller_is_admin(os: "AgentOS", request: Request) -> bool:
    """Whether the caller may administer this AgentOS, by the rule the /users admin API applies:
    everyone on an AgentOS with no authentication, the security-key holder, a token carrying the
    admin scope where a scope plane runs, or a subject holding an admin role."""
    from agno.os.authz.admin_router import _make_require_admin

    require_admin = _make_require_admin(os._authz_role_store, auth_enabled=os._auth_configured())
    try:
        await require_admin(request)
    except HTTPException:
        return False
    except Exception as e:
        # The role store could not be read, so an admin role cannot be confirmed. The caller gets
        # the report every caller gets; /config is loaded on every connect and must still answer.
        logger.debug(f"Could not read the role store to check for an admin role: {e}")
        return False
    return True


async def _authorization_report(os: "AgentOS", request: Request, is_admin: bool) -> AuthorizationReport:
    """The /config authorization block: the mode for every caller, the detail for administrators."""
    from agno.os.auth import _authorization_enforced, token_scopes_are_authoritative

    app = request.app
    enabled = _authorization_enforced(app)
    report = AuthorizationReport(
        enabled=enabled,
        mode=get_effective_auth_mode(settings=os.settings, authorization=os.authorization, app=app),
        user_isolation=bool(getattr(app.state, "user_isolation_enabled", False)),
    )
    if not is_admin:
        return report

    role_store = os._authz_role_store
    report.managed_roles = bool(enabled and role_store is not None and role_store.roles_decide)
    if report.managed_roles:
        try:
            report.default_role = await role_store.adefault_role()
        except Exception as e:
            # A role store that cannot be read leaves the default role out, as when none is set
            logger.debug(f"Could not read the default role: {e}")
    report.roles_from_token = bool(report.managed_roles and role_store.roles_claim)
    report.token_scopes_trusted = bool(enabled and token_scopes_are_authoritative(request))
    # The audience is checked only when a JWT is what authenticates the request and the
    # check resolves to a value to compare against.
    report.audience_verified = bool(
        report.mode == "jwt"
        and resolve_expected_audience(
            verify_audience=bool(getattr(app.state, "jwt_verify_audience", False)),
            audience=getattr(app.state, "jwt_audience", None),
            os_id=getattr(app.state, "agent_os_id", None),
        )
    )
    return report


def _agno_tracing_is_active() -> bool:
    try:
        from agno.tracing.setup import is_agno_tracing_active
    except ImportError:
        return False
    return is_agno_tracing_active()


def _component_telemetry_flags(components: List[Any]) -> List[bool]:
    """The telemetry flag of every local agent, team and workflow reachable from the given components.

    Team members and the agents, teams and workflows inside workflow steps send their own run
    telemetry, whatever the flag on the team or workflow that holds them.
    """
    from agno.agent import Agent
    from agno.team import Team
    from agno.workflow import Workflow

    flags: List[bool] = []
    visited: set = set()
    pending: List[Any] = list(components)
    while pending:
        node = pending.pop()
        if node is None or id(node) in visited:
            continue
        visited.add(id(node))
        if isinstance(node, (Agent, Team, Workflow)):
            flags.append(bool(node.telemetry))
        if isinstance(node, Agent):
            continue
        # A team's members, a workflow's coordinator agent and step tree, a step's executor,
        # and the branches of a step container.
        for attr in ("members", "agent", "team", "workflow", "steps", "else_steps", "choices"):
            child = getattr(node, attr, None)
            if isinstance(child, (list, tuple)):
                pending.extend(child)
            elif child is not None:
                pending.append(child)
    return flags


def _telemetry_is_on(os: "AgentOS") -> bool:
    """AgentOS(telemetry=...) covers only the launch ping; each component sends its own run telemetry."""
    if os.telemetry:
        return True
    flags = _component_telemetry_flags([*os._agents, *os._teams, *os._workflows])
    # Components apply AGNO_TELEMETRY over their own flag each time they send.
    env = getenv("AGNO_TELEMETRY")
    if env is not None:
        return bool(flags) and env.lower() == "true"
    return any(flags)


async def _knowledge_with_actions(os: "AgentOS") -> KnowledgeReport:
    from agno.os.routers.knowledge.refresh import _actions, _inventory

    # Per-caller permissions belong only on this response, never on shared config.
    report = _knowledge_report(os)
    managed = _inventory(os)
    for collection in report.knowledge_instances or []:
        if collection.id in managed:
            collection.refresh_actions = await _actions(os, collection.id)
    return report


def _knowledge_report(os: "AgentOS") -> KnowledgeReport:
    knowledge = os._get_knowledge_config()
    return KnowledgeReport(**knowledge.model_dump(), enabled=bool(knowledge.knowledge_instances))


def _cross_container() -> bool:
    """Both transports are process-wide and a custom one wins over QueueConfig(redis=...), so read what is installed."""
    from agno.os.event_streams import get_event_stream
    from agno.os.event_streams.in_memory import InMemoryEventStream
    from agno.run.cancel import get_cancellation_manager
    from agno.run.cancellation_management.in_memory_cancellation_manager import InMemoryRunCancellationManager

    return not isinstance(get_event_stream(), InMemoryEventStream) and not isinstance(
        get_cancellation_manager(), InMemoryRunCancellationManager
    )


def _feature_blocks(os: "AgentOS", request: Request, is_admin: bool) -> Dict[str, Any]:
    """The /config feature blocks without a detail block of their own. Directory, audit and public are admin-only."""
    blocks: Dict[str, Any] = dict(
        # The poller starts only with a database to read schedules from.
        scheduler=FeatureStatus(enabled=bool(os._scheduler_enabled and os.db is not None)),
        mcp=FeatureStatus(enabled=bool(os.mcp)),
        manager=FeatureStatus(enabled=os._manager is not None),
        media_storage=MediaStorageStatus(
            enabled=os.media_storage is not None,
            backend=getattr(os.media_storage, "backend_name", None),
        ),
        telemetry=FeatureStatus(enabled=_telemetry_is_on(os)),
    )
    if not is_admin:
        return blocks

    state = request.app.state
    directory_on = getattr(state, "user_store", None) is not None
    blocks["user_directory"] = UserDirectoryStatus(
        enabled=directory_on,
        auto_provision=bool(directory_on and getattr(state, "user_auto_provision", False)),
        fail_closed=bool(directory_on and getattr(state, "user_directory_fail_closed", False)),
    )
    audit_sink = getattr(state, "authz_audit", None)
    # Both audit trails are served by the /authz router, which is mounted only with managed roles.
    role_store = os._authz_role_store
    blocks["audit"] = AuditStatus(
        enabled=audit_sink is not None,
        changes_readable=bool(role_store is not None and role_store._audit_readable),
        decisions_readable=bool(
            role_store is not None and audit_sink is not None and hasattr(audit_sink, "read_decisions")
        ),
    )
    # The policy the public middleware admits outside requests by; absent without a public surface.
    policy = getattr(state, "public_route_policy", None)
    selected = policy.selected if policy is not None else {}
    blocks["public"] = PublicStatus(
        enabled=policy is not None,
        agents=sorted(selected.get("agents", ())),
        teams=sorted(selected.get("teams", ())),
        workflows=sorted(selected.get("workflows", ())),
        mcp=bool(policy is not None and policy.mcp),
    )
    return blocks


def _collect_unique_models(os: "AgentOS") -> List[Model]:
    """Return unique (id, provider) models in use across agents and teams."""
    unique_models: dict = {}
    for agent in os.agents or []:
        if isinstance(agent, AgentFactory):
            continue
        model = _extract_model(agent)
        if model and model.id is not None and model.provider is not None:
            unique_models.setdefault((model.id, model.provider), model)
    for team in os.teams or []:
        if isinstance(team, TeamFactory):
            continue
        model = _extract_model(team)
        if model and model.id is not None and model.provider is not None:
            unique_models.setdefault((model.id, model.provider), model)
    return list(unique_models.values())


def _mcp_info(os: "AgentOS", *, public_only: bool = False) -> McpInfo:
    """Describe the MCP transport available to the caller."""
    if not os.mcp:
        return McpInfo()

    # PublicSurface gates the transport separately from the authenticated HTTP runner.
    config = os.mcp_config
    transport = os.public is None or os.public.mcp
    runner = not public_only and (config is None or config.tool_run_endpoint)
    if not transport and not runner:
        return McpInfo()

    oauth = None
    if transport and os.mcp_auth is not None:
        from agno.os.mcp_auth import describe_mcp_auth
        from agno.os.schema import McpOAuthInfo

        provider = os._get_mcp_auth_provider()
        if provider is not None:
            oauth = McpOAuthInfo(**describe_mcp_auth(provider))
    return McpInfo(
        enabled=transport,
        path=(config.path if config is not None else None) or "/mcp",
        oauth=oauth,
        tool_run_endpoint=runner,
    )


def get_info_router(os: "AgentOS") -> APIRouter:
    """
    Create an unauthenticated router that returns lightweight OS metadata.
    """
    router = APIRouter(tags=["Core"])

    @router.get(
        "/info",
        operation_id="get_info",
        summary="Get OS Info",
        description="Return lightweight, unauthenticated metadata about this AgentOS instance.",
        response_model=InfoResponse,
    )
    async def get_info(request: Request, response: Response) -> InfoResponse:
        policy = getattr(request.app.state, "public_route_policy", None)
        public_selection = None
        if (
            policy is not None
            and policy.authenticated_api
            and getattr(request.state, "_agno_verified_api_jwt", None) is not _VERIFIED_API_JWT
        ):
            public_selection = policy.selected
            response.headers["Vary"] = "Authorization"
        return InfoResponse(
            os_id=os.id or "Unnamed OS",
            name=os.name,
            os_version=os.version or "1.0.0",
            agno_version=agno_version,
            agent_count=len(public_selection["agents"] if public_selection is not None else os.agents or []),
            team_count=len(public_selection["teams"] if public_selection is not None else os.teams or []),
            workflow_count=len(public_selection["workflows"] if public_selection is not None else os.workflows or []),
            readiness_path="/readyz" if policy is not None else None,
            mcp=_mcp_info(os, public_only=public_selection is not None),
            auth_mode=get_effective_auth_mode(
                settings=os.settings,
                authorization=os.authorization,
                app=request.app,
            ),
            # The effective flag get_app() recorded: the top-level user_isolation switch OR'd with
            # the legacy AuthorizationConfig(user_isolation=...). A client reads it with auth_mode to
            # know whether it has to name the user itself (see the field description).
            user_isolation=bool(getattr(request.app.state, "user_isolation_enabled", False)),
        )

    return router


PUBLIC_WS_AUTH_TIMEOUT = 10.0
PUBLIC_WS_MAX_AUTH_ATTEMPTS = 5


def get_websocket_router(
    os: "AgentOS",
    settings: AgnoAPISettings = AgnoAPISettings(),
) -> APIRouter:
    """
    Create WebSocket router without HTTP authentication dependencies.
    WebSocket endpoints handle authentication internally via message-based auth.

    Supports both JWT and legacy (os_security_key) authentication.
    When JWT is configured (via authorization=True on AgentOS), tokens are
    validated using the JWTValidator stored on app.state. Scopes from the
    JWT are enforced before workflow execution.
    """
    ws_router = APIRouter()

    @ws_router.websocket(
        "/workflows/ws",
        name="workflow_websocket",
    )
    async def workflow_websocket_endpoint(websocket: WebSocket):
        """WebSocket endpoint for receiving real-time workflow events"""
        # Check if JWT validator is configured (set by AgentOS when authorization=True
        # or, for the manual app.add_middleware(JWTMiddleware, ...) path, resolved
        # lazily from app.user_middleware so the FIRST WebSocket connection cannot
        # see requires_auth=False before any HTTP request has been handled).
        ws_jwt_config = resolve_ws_jwt_config(websocket.app)
        jwt_validator: Optional[JWTValidator] = ws_jwt_config.get("validator")
        ws_verify_audience: bool = ws_jwt_config.get("verify_audience", False)
        ws_audience = ws_jwt_config.get("audience")
        ws_admin_scope: str = ws_jwt_config.get("admin_scope") or AgentOSScope.ADMIN.value
        ws_user_isolation_enabled: bool = bool(ws_jwt_config.get("user_isolation", False))
        # Derive the scope required to run a workflow from the shared scope-mapping table
        # (same source REST and MCP use) instead of hardcoding "workflows:run" here, so a
        # change to the mapping applies to the WebSocket surface automatically.
        ws_workflow_run_scopes: List[str] = get_required_scopes_for_route(
            get_default_scope_mappings(), "POST", "/workflows/_/runs"
        )
        # Resolve the authorization provider once for this connection. With no provider
        # configured this is the default ScopeAuthorizationProvider, whose
        # authorize_route is a thin wrapper over has_required_scopes — so the WS gate
        # stays byte-identical to v2.7. A managed-role / custom provider enforces its
        # model at the same three points (start / reconnect / continue) instead.
        from agno.os.auth import resolve_authorization_provider
        from agno.os.authz.provider import AuthorizationContext

        ws_authorization_provider = resolve_authorization_provider(websocket.app)

        def ws_is_service_account() -> bool:
            # Decided from the authenticated principal, not a flag set at PAT login: a socket
            # can re-authenticate, and a flag left over from a PAT would let a later JWT be
            # decided on its raw token scopes under a managed-roles plane. A JWT cannot carry
            # an ``sa:`` subject (reserved principals are refused at login).
            from agno.db.schemas.service_accounts import SERVICE_ACCOUNT_PRINCIPAL_PREFIX

            uid = websocket_user_context.get("user_id")
            return isinstance(uid, str) and uid.startswith(SERVICE_ACCOUNT_PRINCIPAL_PREFIX)

        async def ws_authorize_workflow(workflow_id: Optional[str]) -> bool:
            """Route-gate a workflow WS action through the provider, mirroring the REST
            POST /workflows/{id}/runs gate (same required scopes, same resource ctx).

            Awaits the provider's async path so the decision -- and its audit write -- stay off
            the event loop and work against an async database, like the REST gate."""
            ctx = AuthorizationContext(
                principal_id=websocket_user_context.get("user_id"),
                scopes=list(websocket_user_context.get("scopes", []) or []),
                claims=websocket_user_context.get("payload") or {},
                resource_type="workflows",
                resource_id=workflow_id,
                action="run",
                admin_scope=ws_admin_scope,
            )
            # Legacy PATs carry stored scopes. Declared accounts use the current managed role.
            provider = ws_authorization_provider
            service_account = ws_is_service_account()
            credential = websocket_user_context.get("credential_id")
            valid = True
            if service_account and credential:
                from agno.os.authz.run_context import _refresh_credential_role

                ctx._credential_id = credential
                valid = await _refresh_credential_role(websocket.app, ctx)
            elif service_account:
                from agno.os.auth import _default_authorization_provider

                provider = _default_authorization_provider()
            allowed = valid and await provider.aauthorize_route(ctx, ws_workflow_run_scopes)
            public_policy = getattr(websocket.app.state, "public_route_policy", None)
            required_scopes = ws_workflow_run_scopes
            if allowed and service_account and public_policy is not None:
                private_check = await public_policy._check_service_account(
                    "workflows",
                    workflow_id,
                    ctx.scopes,
                    is_admin=ws_is_admin(),
                    role_id=ctx.roles[0] if ctx.roles else None,
                )
                allowed = private_check.allowed
                required_scopes = private_check.required_scopes or required_scopes
            # Same access trail the REST gate writes to: the equivalent
            # POST /workflows/{id}/runs decision is recorded, so the streaming
            # transport must not be a blind spot in the audit.
            from agno.os.authz.audit import arecord_decision

            await arecord_decision(
                websocket.app,
                allowed=allowed,
                target=f"WS /workflows/{workflow_id or '_'}/runs",
                principal=ctx.principal_id,
                required_scopes=required_scopes,
                scopes=ctx.scopes,
                claims=ctx.claims,
                reason=None if allowed else "ws_workflow_denied",
            )
            return allowed

        jwt_auth_enabled = jwt_validator is not None
        # auth_required is True when JWTMiddleware is configured, even if the
        # validator could not be constructed (e.g. bad JWKS path). This prevents
        # silently falling through to unauthenticated mode on misconfiguration.
        jwt_auth_required = bool(ws_jwt_config.get("auth_required", False))

        # Determine auth requirements - JWT takes precedence over legacy
        requires_auth = jwt_auth_enabled or jwt_auth_required or bool(settings.os_security_key)

        await websocket_manager.connect(websocket, requires_auth=requires_auth)

        public_authenticated = websocket.scope.get("_agno_public_ws_authenticated")
        auth_deadline = asyncio.get_running_loop().time() + PUBLIC_WS_AUTH_TIMEOUT
        auth_attempts = 0

        # Store user context from the authenticated identity (JWT or service account)
        websocket_user_context: Dict[str, Any] = {}

        def workflow_authority():
            # Capture the principal for work that may outlive a subsequent login on this socket.
            from contextlib import nullcontext

            from agno.run.authorization import RunAuthorization, authorization_scope

            credential = websocket_user_context.get("credential_id")
            if not credential:
                return nullcontext()
            context = AuthorizationContext(
                principal_id=websocket_user_context["user_id"], roles=[websocket_user_context["role_id"]]
            )
            authority = RunAuthorization(ws_authorization_provider, context, service_account=True, enforce_tools=False)
            authority.context._credential_id = credential
            return authorization_scope(lambda: authority)

        def scope_enforcement_active() -> bool:
            # JWT deployments always enforce scopes. Service-account identities do
            # too -- their scopes are first-party ACL data, enforced in every
            # deployment mode (same rule as REST and MCP). Security-key auth
            # attaches no scopes and retains full access.
            return jwt_auth_enabled or "scopes" in websocket_user_context

        from agno.os.auth import token_scopes_are_authoritative

        # Resolved once per connection: does a token's `scopes` claim carry authorization
        # weight on this OS? (See agno.os.auth.token_scopes_are_authoritative.)
        ws_token_scopes_authoritative = token_scopes_are_authoritative(websocket.app)

        def ws_is_admin() -> bool:
            # A token's admin scope confers WS admin only when scopes are authoritative
            # (a scope plane), or for a service-account/PAT (always scope-enforced). Under
            # a managed-roles/ReBAC plane a raw JWT admin scope is ignored elsewhere, so it
            # must NOT skip the per-action provider gate or drop run-ownership here either.
            scopes = websocket_user_context.get("scopes", []) or []
            if ws_admin_scope not in scopes:
                return False
            return ws_is_service_account() or ws_token_scopes_authoritative

        async def ws_user_disabled_now() -> bool:
            # Re-check the directory kill-switch for THIS action. The connect-time check is
            # not enough: the socket is long-lived and multi-request, so a user disabled
            # (revoked) AFTER they authenticated must still be denied on their next
            # privileged action. On a directory error, honour user_directory_fail_closed.
            # Awaited so the check works against an async directory too.
            store = getattr(getattr(websocket.app, "state", None), "user_store", None)
            uid = websocket_user_context.get("user_id")
            if store is None or not uid:
                return False
            try:
                return bool(await store.ais_disabled(uid))
            except Exception as e:
                fail_closed = bool(getattr(websocket.app.state, "user_directory_fail_closed", False))
                logger.warning(
                    f"user directory check failed for {uid!r}: {e} (failing {'closed' if fail_closed else 'open'})"
                )
                return fail_closed

        async def _ws_run_continuation_blocked_reason(run_id: Optional[str]) -> Optional[str]:
            # Approval gate for the WS continue path, mirroring the REST /continue
            # dependency. A SimpleNamespace shim carries the WS auth context so the shared
            # decision -- including its provider-aware admin (approvals:write) bypass --
            # resolves exactly as it does on REST/MCP.
            from types import SimpleNamespace

            from agno.os.auth import run_continuation_blocked_reason

            scopes = list(websocket_user_context.get("scopes", []) or [])
            shim = SimpleNamespace(
                state=SimpleNamespace(
                    user_id=websocket_user_context.get("user_id"),
                    _agno_service_role=websocket_user_context.get("role_id"),
                    scopes=scopes,
                    claims=websocket_user_context.get("payload") or {},
                    admin_scope=ws_admin_scope,
                    authorization_enabled=scope_enforcement_active(),
                ),
                app=websocket.app,
            )
            return await run_continuation_blocked_reason(
                getattr(os, "db", None),
                run_id,
                authorization_enabled=scope_enforcement_active(),
                user_scopes=scopes,
                request=shim,
            )

        try:
            while True:
                if public_authenticated is not None and requires_auth:
                    if websocket_manager.is_authenticated(websocket):
                        public_authenticated()
                        public_authenticated = None
                        data = await websocket.receive_text()
                    else:
                        if auth_attempts >= PUBLIC_WS_MAX_AUTH_ATTEMPTS:
                            await websocket.close(code=1008)
                            return
                        # A fixed deadline prevents ping/auth messages from extending
                        # the lifetime of an unauthenticated public connection.
                        remaining = auth_deadline - asyncio.get_running_loop().time()
                        try:
                            data = await asyncio.wait_for(websocket.receive_text(), timeout=remaining)
                        except asyncio.TimeoutError:
                            await websocket.close(code=1008)
                            return
                else:
                    data = await websocket.receive_text()
                message = json.loads(data)
                action = message.get("action")

                # Handle authentication first
                if action == "authenticate":
                    if public_authenticated is not None:
                        auth_attempts += 1
                    token = message.get("token")
                    if not token:
                        await websocket.send_text(json.dumps({"event": "auth_error", "error": "Token is required"}))
                        continue

                    if token.startswith(SERVICE_ACCOUNT_TOKEN_PREFIX):
                        # Service-account PATs are opaque first-party credentials --
                        # never decoded as JWTs (mirroring the REST middleware's
                        # prefix dispatch) and verified fail-closed in every
                        # deployment mode.
                        client_key = websocket.client.host if websocket.client else None
                        verification = await verify_websocket_service_account(
                            token, websocket.app, client_key=client_key
                        )
                        account = verification.account if verification is not None and verification.ok else None
                        if account is not None:
                            # Attach the account identity so the same RBAC and
                            # attribution gates that police JWTs apply to PATs.
                            websocket_user_context["role_id"] = getattr(verification, "role_id", None)
                            websocket_user_context["credential_id"] = getattr(verification, "credential_id", None)
                            websocket_user_context["user_id"] = account.principal
                            websocket_user_context["scopes"] = list(account.scopes)
                            # Drop the claims of any JWT this socket authenticated with before,
                            # so no gate reads another identity's claims for the PAT.
                            websocket_user_context.pop("payload", None)
                            await websocket_manager.authenticate_websocket(websocket)
                            await websocket.send_text(
                                json.dumps(
                                    {
                                        "event": "authenticated",
                                        "message": "Service account authentication successful.",
                                        "user_id": account.principal,
                                    }
                                )
                            )
                        else:
                            error_msg = "Invalid or expired service account token"
                            if verification is not None and verification.status == VerificationStatus.THROTTLED:
                                error_msg = "Too many failed authentication attempts"
                            elif verification is not None and verification.status == VerificationStatus.UNAVAILABLE:
                                error_msg = "Authentication is temporarily unavailable"
                            await websocket.send_text(json.dumps({"event": "auth_error", "error": error_msg}))
                        continue

                    if jwt_auth_required and not jwt_auth_enabled:
                        # JWTMiddleware is configured but the validator could
                        # not be constructed (e.g. bad JWKS path). Reject
                        # rather than silently falling through to legacy auth.
                        await websocket.send_text(
                            json.dumps(
                                {
                                    "event": "auth_error",
                                    "error": "JWT authentication is misconfigured on the server",
                                    "error_type": "server_error",
                                }
                            )
                        )
                        continue
                    elif jwt_auth_enabled and jwt_validator:
                        # Use JWT validator for token validation. Honour the
                        # configured audience so verify_audience=True applies to
                        # WebSocket tokens, not just HTTP requests.
                        try:
                            expected_audience = resolve_expected_audience(
                                verify_audience=ws_verify_audience,
                                audience=ws_audience,
                                os_id=getattr(websocket.app.state, "agent_os_id", None),
                            )
                            payload = jwt_validator.validate_token(token, expected_audience)
                            claims = jwt_validator.extract_claims(payload)

                            # A JWT must not claim a reserved principal (a service account's
                            # sa:... or the scheduler) as its subject; mirrors the HTTP
                            # middleware so WS run attribution/ownership cannot be spoofed.
                            if is_reserved_principal(claims.get("user_id")):
                                await websocket.send_text(
                                    json.dumps(
                                        {
                                            "event": "auth_error",
                                            "error": "Invalid token subject",
                                            "error_type": "invalid_token",
                                        }
                                    )
                                )
                                continue

                            # User directory kill-switch: enforce the disabled flag
                            # at WS connect, mirroring the HTTP middleware. A disabled
                            # user is rejected even with a valid token. (HTTP enforces
                            # this per-request; the WebSocket enforces it at connect.)
                            user_store = getattr(getattr(websocket.app, "state", None), "user_store", None)
                            ws_user_id = claims.get("user_id")
                            if user_store is not None and ws_user_id:
                                try:
                                    if getattr(websocket.app.state, "user_auto_provision", False):
                                        provisioned = await aprovision_user_with_default_role(
                                            user_store,
                                            getattr(websocket.app.state, "role_store", None),
                                            ws_user_id,
                                            payload,
                                            email_claim=getattr(websocket.app.state, "user_email_claim", "email"),
                                            name_claim=getattr(websocket.app.state, "user_name_claim", "name"),
                                        )
                                        ws_disabled = (
                                            bool(provisioned.get("disabled")) if provisioned is not None else False
                                        )
                                    else:
                                        ws_disabled = await user_store.ais_disabled(ws_user_id)
                                except Exception as e:  # directory unreachable: honour configured policy
                                    fail_closed = bool(
                                        getattr(websocket.app.state, "user_directory_fail_closed", False)
                                    )
                                    logger.warning(
                                        f"user directory check failed for {ws_user_id!r}: {e} "
                                        f"(failing {'closed' if fail_closed else 'open'})"
                                    )
                                    if fail_closed:
                                        await websocket.send_text(
                                            json.dumps(
                                                {
                                                    "event": "auth_error",
                                                    "error": "User directory unavailable",
                                                    "error_type": "server_error",
                                                }
                                            )
                                        )
                                        continue
                                    ws_disabled = False
                                if ws_disabled:
                                    logger.warning(f"Disabled user denied on WebSocket: {ws_user_id}")
                                    await websocket.send_text(
                                        json.dumps(
                                            {
                                                "event": "auth_error",
                                                "error": "User is disabled",
                                                "error_type": "user_disabled",
                                            }
                                        )
                                    )
                                    continue

                            await websocket_manager.authenticate_websocket(websocket)

                            # Store user context from JWT
                            websocket_user_context.pop("role_id", None)
                            websocket_user_context.pop("credential_id", None)
                            websocket_user_context["user_id"] = claims["user_id"]
                            websocket_user_context["scopes"] = claims["scopes"]
                            # Factories read this as ctx.trusted.claims; carry the restricted scopes.
                            websocket_user_context["payload"] = restrict_scope_claims(
                                payload, claims["scopes"], jwt_validator.scopes_claim
                            )

                            await websocket.send_text(
                                json.dumps(
                                    {
                                        "event": "authenticated",
                                        "message": "JWT authentication successful.",
                                        "user_id": claims["user_id"],
                                    }
                                )
                            )
                        except Exception as e:
                            error_msg = str(e) if str(e) else "Invalid token"
                            error_type = "expired" if "expired" in error_msg.lower() else "invalid_token"
                            await websocket.send_text(
                                json.dumps({"event": "auth_error", "error": error_msg, "error_type": error_type})
                            )
                        continue
                    elif validate_websocket_token(token, settings):
                        # Legacy os_security_key authentication
                        await websocket_manager.authenticate_websocket(websocket)
                    else:
                        await websocket.send_text(json.dumps({"event": "auth_error", "error": "Invalid token"}))
                    continue

                # Check authentication for all other actions (only when required)
                elif requires_auth and not websocket_manager.is_authenticated(websocket):
                    auth_type = "JWT" if (jwt_auth_enabled or jwt_auth_required) else "bearer token"
                    await websocket.send_text(
                        json.dumps(
                            {
                                "event": "auth_required",
                                "error": f"Authentication required. Send authenticate action with valid {auth_type}.",
                            }
                        )
                    )
                    continue

                # Handle authenticated actions
                elif action == "ping":
                    await websocket.send_text(json.dumps({"event": "pong"}))

                elif action == "start-workflow":
                    # Enforce workflow-level RBAC whenever scope enforcement is
                    # active (JWT auth, or a service-account identity).
                    # Check RBAC unconditionally — do not skip when workflow_id
                    # is absent, otherwise an unauthenticated-scope caller can
                    # bypass the permission gate by omitting workflow_id and
                    # letting the downstream handler reject it *after* any
                    # side-effects.
                    workflow_id = message.get("workflow_id")
                    if scope_enforcement_active():
                        if await ws_user_disabled_now():
                            await websocket.send_text(json.dumps({"event": "error", "error": "User is disabled"}))
                            continue
                        if not await ws_authorize_workflow(workflow_id):
                            await websocket.send_text(
                                json.dumps({"event": "error", "error": "Insufficient permissions to run this workflow"})
                            )
                            continue

                    # Force user_id from the authenticated identity (JWT sub or
                    # service-account principal) for non-admin callers so the
                    # client cannot attribute a run to another user by spoofing
                    # the field.
                    auth_user_id = websocket_user_context.get("user_id")
                    is_admin = ws_is_admin()
                    if is_admin:
                        if auth_user_id:
                            message.setdefault("user_id", auth_user_id)
                    elif auth_user_id or ws_user_isolation_enabled:
                        # Under isolation the client's own value is never an identity, so overwrite it
                        # even when the token carries no subject: get_scoped_user_id_for_ws then
                        # scopes on nothing rather than on a caller-chosen value.
                        message["user_id"] = auth_user_id

                    ws_auth = WebSocketAuthContext(
                        jwt_enabled=scope_enforcement_active(),
                        is_admin=is_admin,
                        user_isolation_enabled=ws_user_isolation_enabled,
                    )
                    with workflow_authority():
                        await handle_workflow_via_websocket(
                            websocket, message, os, ws_user_context=websocket_user_context, ws_auth=ws_auth
                        )

                elif action == "reconnect":
                    # Force user_id from the authenticated identity for non-admins
                    # so reconnecting cannot read another user's run events by
                    # swapping user_id.
                    auth_user_id = websocket_user_context.get("user_id")
                    is_admin = ws_is_admin()
                    if is_admin:
                        if auth_user_id:
                            message.setdefault("user_id", auth_user_id)
                    elif auth_user_id or ws_user_isolation_enabled:
                        # Under isolation the client's own value is never an identity, so overwrite it
                        # even when the token carries no subject: get_scoped_user_id_for_ws then
                        # scopes on nothing rather than on a caller-chosen value.
                        message["user_id"] = auth_user_id

                    # Enforce workflow-level RBAC at reconnect just like
                    # start-workflow does. RBAC fires whenever JWT auth is on
                    # (independent of user isolation) so a token with no
                    # workflows:run can't subscribe to a buffered run by
                    # guessing its run_id. The workflow_id requirement, by
                    # contrast, only matters when user isolation is enabled —
                    # that's when the downstream session/component check
                    # actually uses it.
                    workflow_id_for_reconnect = message.get("workflow_id")
                    if scope_enforcement_active() and await ws_user_disabled_now():
                        await websocket.send_text(json.dumps({"event": "error", "error": "User is disabled"}))
                        continue
                    if scope_enforcement_active() and not is_admin:
                        if ws_user_isolation_enabled and not workflow_id_for_reconnect:
                            await websocket.send_text(
                                json.dumps(
                                    {
                                        "event": "error",
                                        "error": WORKFLOW_ID_REQUIRED_RECONNECT,
                                    }
                                )
                            )
                            continue

                        if not await ws_authorize_workflow(workflow_id_for_reconnect):
                            await websocket.send_text(
                                json.dumps(
                                    {
                                        "event": "error",
                                        "error": INSUFFICIENT_PERMISSIONS_WS_RECONNECT,
                                    }
                                )
                            )
                            continue

                    # Pass auth context out-of-band so the handler doesn't
                    # have to read internal flags out of the client message.
                    ws_auth = WebSocketAuthContext(
                        jwt_enabled=scope_enforcement_active(),
                        is_admin=is_admin,
                        user_isolation_enabled=ws_user_isolation_enabled,
                    )
                    await handle_workflow_subscription(websocket, message, os, ws_auth=ws_auth)

                elif action == "continue-workflow":
                    # Enforce workflow-level RBAC, mirroring start-workflow.
                    workflow_id = message.get("workflow_id")
                    if scope_enforcement_active():
                        if await ws_user_disabled_now():
                            await websocket.send_text(json.dumps({"event": "error", "error": "User is disabled"}))
                            continue
                        if not await ws_authorize_workflow(workflow_id):
                            await websocket.send_text(
                                json.dumps(
                                    {"event": "error", "error": "Insufficient permissions to continue this workflow"}
                                )
                            )
                            continue

                        # Same admin-approval gate the REST /continue route and the MCP
                        # continue_run tool enforce: a run paused on an admin-required
                        # approval must not be self-continued by its initiator over WS.
                        blocked = await _ws_run_continuation_blocked_reason(message.get("run_id"))
                        if blocked:
                            await websocket.send_text(json.dumps({"event": "error", "error": blocked}))
                            continue

                    # Force user_id from the authenticated identity for non-admin
                    # callers so the client cannot continue another user's paused
                    # run by spoofing the field.
                    auth_user_id = websocket_user_context.get("user_id")
                    is_admin = ws_is_admin()
                    if is_admin:
                        if auth_user_id:
                            message.setdefault("user_id", auth_user_id)
                    elif auth_user_id or ws_user_isolation_enabled:
                        # Under isolation the client's own value is never an identity, so overwrite it
                        # even when the token carries no subject: get_scoped_user_id_for_ws then
                        # scopes on nothing rather than on a caller-chosen value.
                        message["user_id"] = auth_user_id

                    ws_auth = WebSocketAuthContext(
                        jwt_enabled=scope_enforcement_active(),
                        is_admin=is_admin,
                        user_isolation_enabled=ws_user_isolation_enabled,
                    )
                    with workflow_authority():
                        await handle_workflow_continue_via_websocket(
                            websocket, message, os, ws_user_context=websocket_user_context, ws_auth=ws_auth
                        )

                else:
                    await websocket.send_text(json.dumps({"event": "error", "error": f"Unknown action: {action}"}))

        except Exception as e:
            if "1012" not in str(e) and "1001" not in str(e):
                logger.exception("WebSocket error")
        finally:
            # Clean up the websocket connection and any live tail pump
            from agno.os.routers.workflows.router import cancel_subscription_pump

            await cancel_subscription_pump(websocket)
            await websocket_manager.disconnect_websocket(websocket)

    setattr(workflow_websocket_endpoint, "_agno_authenticated_workflow_socket", True)
    return ws_router
