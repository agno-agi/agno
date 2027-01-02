"""Bind verified request identity to SDK tool authorization."""

import json
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Dict, Iterator, Optional
from urllib.parse import unquote

from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from agno.db.schemas.scheduler import SCHEDULE_ID_HEADER
from agno.os._public_context import _public_request
from agno.os.authz.provider import AuthorizationContext
from agno.run.authorization import AUTHORIZATION_HEADER, RunAuthorization, authorization_scope
from agno.run.origin import _admission
from agno.run.schedule import schedule_dispatch

# A JWT can bind sessions and tenant inputs even when the deployment does not
# enforce roles. Keep those constraints separate from tool permissions.
_request_overrides: ContextVar[Optional[Callable[[], Dict[str, Any]]]] = ContextVar(
    "request_run_overrides", default=None
)
_OVERRIDES_KEY = "_agno_request_overrides"


@contextmanager
def _job_overrides(payload: Dict[str, Any]) -> Iterator[None]:
    overrides = payload.get(_OVERRIDES_KEY)
    token = _request_overrides.set((lambda: overrides) if overrides else None)
    try:
        yield
    finally:
        _request_overrides.reset(token)


def _snapshot_goal_id(snapshot: Dict[str, Any]) -> Optional[str]:
    """The Goal a stored Company authority is bound to.

    Snapshots are saved in Task transitions and in a Routine's grant. One saved by agno 3.2.0
    names the Goal under "company_product_id".
    """
    return snapshot.get("company_goal_id") or snapshot.get("company_product_id")


def restore_authorization(
    app: Any, snapshot: Optional[Dict[str, Any]], *, saved: Optional[bool] = None
) -> Optional[RunAuthorization]:
    """Rebuild an authority from its snapshot.

    saved says where the snapshot came from. True: it was stored with a schedule, a Routine or a
    Task acceptance, and is loaded from there. None: it is in transit (a job queue payload, an
    internal hop), and is saved only if the authority it was taken from was."""
    from agno.os.auth import _default_authorization_provider, resolve_authorization_provider

    if snapshot is None:
        return None
    if saved is None:
        saved = bool(snapshot.get("saved"))
    provider = (
        _default_authorization_provider() if snapshot.get("service_account") else resolve_authorization_provider(app)
    )
    credential_id = snapshot.get("service_account_credential")
    name = snapshot.get("routine_service_account")
    context = AuthorizationContext(**snapshot["context"])
    if credential_id:
        # The worker rechecks this credential before executing. Never use the static PAT
        # provider or a default user role for a managed service account.
        provider = resolve_authorization_provider(app)
        if not context.roles or not snapshot.get("service_account") or name:
            raise PermissionError("Missing service account binding")
        context._credential_id = credential_id
    if name:
        from agno.os.service_accounts import get_principal

        store = getattr(app.state, "role_store", None)
        account = getattr(store, "service_accounts", {}).get(name)
        if (
            store is None
            or not account
            or not snapshot.get("company_routine")
            or context.principal_id != get_principal(name)
        ):
            raise PermissionError("Routine service account is unavailable")
        # Only the deployment names the role. The managed provider evaluates its current grants
        # and denials on both the route and the tools; a bearer token's scopes are never used.
        context = AuthorizationContext(principal_id=get_principal(name), roles=[account.role.id])
        provider = store.provider
    authority = RunAuthorization(
        provider,
        context,
        bool(snapshot.get("service_account")),
        enforce_tools=snapshot.get("enforce_tools", True),
        scheduled=bool(snapshot.get("scheduled")),
        saved=saved,
    )

    if snapshot.get("company_routine"):
        from agno.company.routines import _RoutineAuthorization

        routine_authority = _RoutineAuthorization(
            None if snapshot.get("company_routine_unscoped") else authority,
            routine_id=snapshot.get("company_routine_id"),
            goal_id=_snapshot_goal_id(snapshot),
        )
        routine_authority.finding_run_id = snapshot.get("company_finding_run_id")
        routine_authority.findings_only = snapshot.get("company_findings_only", False)
        routine_authority.service_account_name = name
        routine_authority.context = authority.context
        return routine_authority
    if snapshot.get("company_executor"):
        from agno.company.execution import _ExecutorAuthorization

        executor_authority = _ExecutorAuthorization(authority, task_id=snapshot.get("company_task_id"))
        executor_authority.goal_id = _snapshot_goal_id(snapshot)
        if snapshot.get("company_acceptance") is not None:
            # The acceptance was stored with the Task when a person accepted it
            executor_authority.acceptance = restore_authorization(app, snapshot["company_acceptance"], saved=True)
        return executor_authority
    return authority


async def _refresh_credential_role(app: Any, context: AuthorizationContext) -> bool:
    """Keep the original credential and principal, but use the account's live role."""
    checked = await app.state.service_account_verifier._verify_managed(token_id=context._credential_id)
    if (
        not checked.ok
        or not checked.account
        or not checked.role_id
        or checked.account.principal != context.principal_id
    ):
        return False
    context.roles = [checked.role_id]
    return True


async def _check_job_credential(app: Any, authority: Optional[RunAuthorization], job: Dict[str, Any]) -> None:
    """Recheck the original credential and current role at execution time, including delegated jobs."""
    from dataclasses import replace

    from agno.exceptions import InputCheckError

    if authority is None or not authority.context._credential_id:
        return
    context = authority.context
    if not await _refresh_credential_role(app, context):
        raise InputCheckError("Service account no longer authorized to execute this job")
    # Native refresh runs are private workflows. A deployment identity needs the
    # collection grant here and in the executor, never a generic workflow grant.
    resource, ident, action = job["component_type"] + "s", job["component_id"], "run"
    payload = job.get("payload") or {}
    if resource == "workflows" and (payload.get("scope") or {}).get("source") == "knowledge_refresh":
        resource, ident, action = "knowledge", payload["input"]["knowledge_id"], "refresh"
    if not await authority.provider.acheck(replace(context, resource_type=resource, resource_id=ident, action=action)):
        raise InputCheckError("Service account no longer authorized to execute this job")


def request_authorization(request: Any) -> Optional[RunAuthorization]:
    from agno.os.auth import _authorization_context, _provider_for

    if getattr(request.state, "is_internal_service", False):
        # Nested tools must use the same role the scheduler gate just verified.
        verified = getattr(request.state, "_agno_schedule_authority", None)
        if verified is not None:
            return verified
        raw = request.headers.get(AUTHORIZATION_HEADER)
        # Only the authenticated executor may supply a persisted authority snapshot.
        if raw:
            snapshot = json.loads(raw)
            return restore_authorization(request.app, snapshot)
        if not getattr(request.state, "authorization_enabled", False):
            return None
        # Legacy schedules have no caller grants. Their target can still run, but
        # platform tools must not inherit the executor's broad transport scopes.
        from agno.os.auth import _default_authorization_provider

        return RunAuthorization(_default_authorization_provider(), AuthorizationContext(), enforce_tools=False)
    is_service_account = getattr(request.state, "service_account_name", None) is not None
    if not is_service_account and not getattr(request.state, "authorization_enabled", False):
        return None
    authority = RunAuthorization(
        _provider_for(request),
        _authorization_context(request),
        is_service_account,
        enforce_tools=False,
    )
    authority.context._credential_id = getattr(request.state, "_agno_credential_id", None)
    return authority


class RunAuthorizationMiddleware:
    """Keep streaming, background tasks and WebSockets inside their caller scope.

    Resolve lazily: authentication dependencies and MCP identity bridges can
    establish identity after this middleware has entered the request.
    """

    def __init__(self, app: ASGIApp, authorization_app: Any):
        self.app = app
        self.authorization_app = authorization_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        # A mounted application may replace scope["app"]. Keep the provider of
        # the authenticating AgentOS while sharing the live verified state.
        scope.setdefault("state", {})
        request = HTTPConnection({**scope, "app": self.authorization_app})

        def dispatched_by() -> Optional[str]:
            if getattr(request.state, "is_internal_service", False):
                value = request.headers.get(SCHEDULE_ID_HEADER)
                if value:
                    return unquote(value)
            return None

        def run_overrides() -> Dict[str, Any]:
            state = request.state
            if not getattr(state, "authenticated", False):
                return {}
            overrides = {
                key: getattr(state, key)
                for key in ("session_id", "dependencies", "session_state")
                if getattr(state, key, None) is not None
            }
            return {"user_id": getattr(state, "user_id", None), "values": overrides} if overrides else {}

        overrides_token = _request_overrides.set(run_overrides)
        # A nested AgentOS request may bypass public admission or have no public surface.
        token = _public_request.set(None)
        try:
            with (
                _admission(None),
                schedule_dispatch(dispatched_by),
                authorization_scope(lambda: request_authorization(request)),
            ):
                await self.app(scope, receive, send)
        finally:
            _public_request.reset(token)
            _request_overrides.reset(overrides_token)
