"""Bind verified request identity to SDK tool authorization."""

import json
from typing import Any, Dict, Optional

from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from agno.os.authz.provider import AuthorizationContext
from agno.run.authorization import AUTHORIZATION_HEADER, RunAuthorization, authorization_scope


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
    authority = RunAuthorization(
        provider,
        AuthorizationContext(**snapshot["context"]),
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
            endpoint=snapshot.get("company_routine_endpoint"),
        )
        routine_authority.context = authority.context
        routine_authority.triggered = bool(snapshot.get("company_routine_triggered"))
        if snapshot.get("company_confirmed_by") is not None:
            routine_authority.confirmed_by = restore_authorization(app, snapshot["company_confirmed_by"])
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


def _routine_mark(stored_run: Any) -> Optional[Dict[str, Any]]:
    """The Company Routine a stored run names as the one that started it."""
    from agno.db.schemas.scheduler import COMPANY_ROUTINE_METADATA_KEY

    metadata = getattr(stored_run, "metadata", None)
    mark = metadata.get(COMPANY_ROUTINE_METADATA_KEY) if isinstance(metadata, dict) else None
    return mark if isinstance(mark, dict) else None


async def acontinued_run_authority(app: Any, db: Any, stored_run: Any, caller: Any) -> Optional[RunAuthorization]:
    """The authority a continued run holds when a Company Routine started it, or None for any other run."""
    mark = _routine_mark(stored_run)
    if mark is None:
        return None
    from agno.company.routines import _acontinued_routine_authority

    return await _acontinued_routine_authority(app, db, mark, caller)


def require_routine_authority(stored_run: Any, authority: Any) -> None:
    """Refuse to continue a run that a Company Routine started under any authority but a Routine's."""
    from agno.company.routines import _RoutineAuthorization

    if _routine_mark(stored_run) is not None and not isinstance(authority, _RoutineAuthorization):
        raise PermissionError("A Company Routine started this run, and it cannot be continued from here")


async def akeep_routine_authority(request: Any, db: Any, stored_run: Any) -> None:
    """Continue a run that a Company Routine started under the Routine's authority."""
    from fastapi import HTTPException

    try:
        routine = await acontinued_run_authority(request.app, db, stored_run, _request_authorization(request))
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if routine is not None:
        request.state.routine_authority = routine


def request_authorization(request: Any) -> Optional[RunAuthorization]:
    routine = getattr(request.state, "routine_authority", None)
    return routine if routine is not None else _request_authorization(request)


def _request_authorization(request: Any) -> Optional[RunAuthorization]:
    from agno.os.auth import _authorization_context, _provider_for

    if getattr(request.state, "is_internal_service", False):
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
    return RunAuthorization(
        _provider_for(request),
        _authorization_context(request),
        is_service_account,
        enforce_tools=False,
    )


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
        with authorization_scope(lambda: request_authorization(request)):
            await self.app(scope, receive, send)
