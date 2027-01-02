"""Shared async permission checks for scheduled and accepted run targets."""

import posixpath
from typing import Any, Dict, Literal, Optional, Tuple, cast
from urllib.parse import unquote, urlsplit

from fastapi import HTTPException, Request

from agno.db.schemas.scheduler import EVAL_SUITE_RUN_ENDPOINT_RE, RUN_ENDPOINT_RE, SAVED_EVAL_SUITE_RUN_ENDPOINT_RE
from agno.os.scopes import AgentOSScope, has_required_scopes
from agno.registry._reserved import RESERVED_MEMBER_IDS


def _eval_suite_run_target(request: Request, suite_id: str) -> Optional[Tuple[str, str]]:
    """The ("agents" | "teams", id) the registered suite runs, or None if this OS serves no such suite."""
    from agno.os.utils import get_eval_suite_by_id

    eval_suite = get_eval_suite_by_id(suite_id, getattr(request.app.state, "eval_suites", None))
    if eval_suite is None:
        return None
    case = eval_suite._target
    if case.agent is not None:
        return "agents", cast(str, case.agent.id)
    if case.team is not None:
        return "teams", cast(str, case.team.id)
    return None


async def _require_endpoint_permission(
    request: Request,
    endpoint: str,
    method: str,
    *,
    action: Literal["schedule", "accept"] = "schedule",
    payload: Optional[Dict[str, Any]] = None,
) -> None:
    """Require the caller's run permission before scheduling or accepting work."""
    from agno.os.auth import (
        build_insufficient_permissions_detail,
        caller_scopes_are_authoritative,
        planes_beside_token_scopes,
        scopes_left_for_the_provider,
    )

    path = posixpath.normpath(unquote(urlsplit(endpoint).path))
    parts = path.strip("/").split("/")
    if len(parts) >= 2 and parts[0] in ("agents", "teams", "workflows") and parts[1] in RESERVED_MEMBER_IDS:
        detail = (
            "Manager specialists are internal. Select a registered agent, team or workflow as the Task executor."
            if action == "accept"
            else "Manager specialists are internal. Schedule Super Agent instead."
        )
        raise HTTPException(status_code=409, detail=detail)

    if not getattr(request.state, "authorization_enabled", False):
        return

    caller_scopes = getattr(request.state, "scopes", [])
    admin_scope_raw = getattr(request.state, "admin_scope", None) or getattr(request.app.state, "admin_scope", None)
    admin_scope = admin_scope_raw if isinstance(admin_scope_raw, str) else None

    # Matched on the decoded path, as the server will route it: an encoded id names the same component
    match = RUN_ENDPOINT_RE.match(path) if method.upper() == "POST" else None
    # A suite endpoint is matched with its query, which may carry only the run route's own parameters
    suite_match = EVAL_SUITE_RUN_ENDPOINT_RE.match(endpoint) if method.upper() == "POST" and match is None else None
    saved_suite = (
        action == "schedule"
        and method.upper() == "POST"
        and SAVED_EVAL_SUITE_RUN_ENDPOINT_RE.match(endpoint) is not None
        and SAVED_EVAL_SUITE_RUN_ENDPOINT_RE.match(path) is not None
    )
    scopes_decide = caller_scopes_are_authoritative(request)

    if match is None and suite_match is None and not saved_suite:
        if not scopes_decide:
            # A non-run target is admin-only; a managed/ReBAC plane exposes no generic
            # "is admin" question to pose here, so fail closed.
            raise HTTPException(
                status_code=403,
                detail=(
                    "Accepting a non-run endpoint requires a scope-based authorization plane"
                    if action == "accept"
                    else "Scheduling a non-run endpoint requires a scope-based authorization plane"
                ),
            )
        admin = admin_scope or AgentOSScope.ADMIN.value
        if not has_required_scopes(list(caller_scopes), [admin], admin_scope=admin_scope):
            raise HTTPException(
                status_code=403, detail=f"Only admins can {action} an endpoint that is not a run endpoint"
            )
        if action == "schedule" and getattr(request.app.state, "scheduler_account", None):
            from agno.os.auth import scheduler_http_scopes
            from agno.os.scopes import get_required_scopes_for_route

            required = get_required_scopes_for_route(request.app.state.scope_mappings, method.upper(), path)
            if not scheduler_http_scopes(request.app, method.upper(), path, required):
                raise HTTPException(
                    status_code=422, detail=f"{method.upper()} {path} does not match a schedulable HTTP route"
                )
        return

    from agno.os.auth import _authorization_context, _provider_for

    if suite_match is not None or saved_suite:
        required = ["evals:read", "evals:write"] if saved_suite else ["evals:write"]
        if not (scopes_decide and has_required_scopes(list(caller_scopes), required, admin_scope=admin_scope)):
            if scopes_decide and not planes_beside_token_scopes(request):
                raise HTTPException(status_code=403, detail=build_insufficient_permissions_detail(required))
            evals_ctx = _authorization_context(request, resource_type=None, resource_id=None, action="write")
            evals_ctx.scopes = scopes_left_for_the_provider(request, caller_scopes)
            evals_ctx.roles = evals_ctx.roles or getattr(request.state, "roles", None)
            evals_ctx.admin_scope = admin_scope
            if not await _provider_for(request).aauthorize_route(evals_ctx, required):
                raise HTTPException(status_code=403, detail=build_insufficient_permissions_detail(required))

    if saved_suite:
        from pydantic import ValidationError

        from agno.os.routers.evals.schemas import SavedEvalSuiteRunInput
        from agno.run.authorization import public_payload

        # Re-arming and triggering use the stored body, which also carries the owner's authority.
        try:
            target = SavedEvalSuiteRunInput.model_validate(public_payload(payload))
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Invalid saved eval suite run payload") from exc
        resource_type = "agents" if target.agent_id else "teams"
        resource_id = cast(str, target.agent_id or target.team_id)
    elif suite_match is not None:
        suite_target = _eval_suite_run_target(request, suite_match.group(1))
        if suite_target is None:
            raise HTTPException(status_code=404, detail=f"Eval suite with id '{suite_match.group(1)}' not found")
        resource_type, resource_id = suite_target
    else:
        resource_type, resource_id = match.group(1), match.group(2)  # type: ignore[union-attr]
    required_scope = f"{resource_type}:run"
    if scopes_decide:
        if has_required_scopes(
            list(caller_scopes),
            [required_scope],
            resource_type=resource_type,
            resource_id=resource_id,
            admin_scope=admin_scope,
        ):
            return
        if not planes_beside_token_scopes(request):
            raise HTTPException(status_code=403, detail=build_insufficient_permissions_detail([required_scope]))
    # Decide the target the same way its own route gate would -- through the provider -- so
    # write permission cannot target a component the caller may not run themselves. This is the
    # only question under a managed-roles/ReBAC/custom plane, which ignores the token's scopes.
    # Where token scopes count beside another plane, it is asked after them: a caller whose
    # token does not carry the scope can still hold the target through a stored role.
    ctx = _authorization_context(request, resource_type=resource_type, resource_id=resource_id, action="run")
    ctx.scopes = scopes_left_for_the_provider(request, caller_scopes)
    ctx.roles = ctx.roles or getattr(request.state, "roles", None)
    ctx.admin_scope = admin_scope
    if not await _provider_for(request).acheck(ctx):
        raise HTTPException(status_code=403, detail=build_insufficient_permissions_detail([required_scope]))
