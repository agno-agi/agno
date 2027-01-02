"""Schedule API router -- CRUD + trigger for cron schedules."""

import asyncio
import time
from typing import Any, Dict, Literal, Optional, Sequence
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from agno.db.schemas.scheduler import routine_write_condition
from agno.db.utils import is_unique_violation
from agno.os.middleware.user_scope import caller_is_admin, get_scoped_user_id, resolve_run_user_id
from agno.os.routers.run_permissions import _require_endpoint_permission
from agno.os.routers.schedules.schema import (
    ScheduleCreate,
    ScheduleResponse,
    ScheduleRunResponse,
    ScheduleStateResponse,
    ScheduleUpdate,
)
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.run.authorization import stamp_authorization
from agno.utils.log import log_info

# Valid DB method names that _db_call can invoke
_SchedulerDbMethod = Literal[
    "get_schedule",
    "get_schedule_by_name",
    "get_schedules",
    "create_schedule",
    "update_schedule",
    "delete_schedule",
    "get_schedule_run",
    "get_schedule_runs",
]


def get_schedule_router(
    os_db: Any,
    settings: Any,
    include_agents: Optional[Sequence[Any]] = None,
    include_teams: Optional[Sequence[Any]] = None,
    include_workflows: Optional[Sequence[Any]] = None,
    managed_by: Optional[str] = None,
    company_reads: bool = False,
    agent_os: Any = None,
    defer_activation: bool = False,
) -> APIRouter:
    """Factory that creates and returns the schedule router.

    Args:
        os_db: The AgentOS-level DB adapter (must support scheduler methods).
        settings: AgnoAPISettings instance.
        include_agents: The code-defined agents this process serves. The run routes
            resolve those in process before they consult the component catalog,
            so a schedule aimed at one is exempt from the draft-only refusal: a
            catalog row of the same id never decides whether the endpoint
            answers. Without the list the catalog is the only evidence there is,
            and a code-defined target that also carries a draft row is refused.
        include_teams: Same as ``include_agents`` but for teams.
        include_workflows: Same as ``include_agents`` but for workflows.
        agent_os: Optional Company registry and acceptance-check context for policy validation.
        defer_activation: Save new managed schedules disabled until their owner integration
            explicitly enables them. Matching retries by the creator recover pending creates.

    Returns:
        An APIRouter with all schedule endpoints attached.
    """
    from agno.os.auth import get_authentication_dependency
    from agno.tools.scheduler import code_defined_probe

    router = APIRouter(tags=["Schedules"])
    auth_dependency = get_authentication_dependency(settings)
    is_code_defined = code_defined_probe(include_agents, include_teams, include_workflows)
    pending_key = "_agno_pending_creation"
    if defer_activation and managed_by is None:
        raise ValueError("Deferred activation requires a managed schedule integration")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _check_scheduler_deps() -> None:
        """Raise 503 if croniter/pytz are not installed."""
        try:
            from agno.scheduler.cron import _require_croniter, _require_pytz

            _require_croniter()
            _require_pytz()
        except ImportError as exc:
            raise HTTPException(status_code=503, detail=str(exc))

    async def _db_call(method_name: _SchedulerDbMethod, *args: Any, **kwargs: Any) -> Any:
        fn = getattr(os_db, method_name, None)
        if fn is None:
            raise HTTPException(status_code=503, detail="Scheduler not supported by the configured database")
        try:
            if asyncio.iscoroutinefunction(fn):
                return await fn(*args, **kwargs)
            return fn(*args, **kwargs)
        except NotImplementedError:
            raise HTTPException(status_code=503, detail="Scheduler not supported by the configured database")

    async def _administers(request: Request) -> bool:
        """Whether the caller may stop any schedule. Where nothing checks permissions, every caller may."""
        from agno.os.auth import _authorization_enforced

        if caller_is_admin(request) or not _authorization_enforced(request.app):
            return True
        if agent_os is None:
            return False
        # An administrator can also hold the admin scope through a stored role, with none on the token.
        from agno.os.router import _caller_is_admin

        return await _caller_is_admin(agent_os, request)

    async def _check_reporting(request, payload, account_name=None):
        """Validate the runner's live grants before saving work on its behalf."""
        from agno.company.findings import _arequire_reporting
        from agno.company.intake import _reports_findings
        from agno.os.authz.run_context import restore_authorization
        from agno.run.authorization import AUTHORIZATION_KEY

        if not _reports_findings((payload or {}).get("metadata") or {}):
            return
        snapshot = (payload or {}).get(AUTHORIZATION_KEY)
        if account_name:
            from agno.os.service_accounts import get_principal

            account = agent_os._authz_role_store.service_accounts[account_name]
            await account._require_active(agent_os._service_account_db)
            # Resolve the registered account's current role just as the scheduled run does.
            snapshot = {
                "context": {"principal_id": get_principal(account_name)},
                "company_routine": True,
                "service_account": True,
                "routine_service_account": account_name,
            }
        await _arequire_reporting(restore_authorization(request.app, snapshot, saved=True))

    async def _stamp_run(row, request, *, existing=None, selected=False):
        from agno.company.routine_binding import approves_work, binding_payload, stored_binding
        from agno.db.schemas.scheduler import Schedule
        from agno.run.authorization import AUTHORIZATION_KEY

        payload = stamp_authorization(row.get("payload"))
        if managed_by != "company":
            return payload
        if not agent_os.authorization:
            await _check_reporting(request, payload)
            return payload
        schedule = Schedule.from_dict({**row, "payload": payload})
        previous = stored_binding(Schedule.from_dict(existing)) if existing else {}
        name = ((payload or {}).get("metadata") or {}).get("service_account")
        if not selected and previous:
            name = previous.get("account")
            if name and approves_work(previous, schedule):
                # The acceptance policy carries its own grant. Preserve the run grant for unchanged work.
                return {**(payload or {}), AUTHORIZATION_KEY: existing["payload"][AUTHORIZATION_KEY]}
        if not name and not selected and not previous:
            await _check_reporting(request, payload)
            return payload
        if name or selected:
            snapshot = (payload or {}).get(AUTHORIZATION_KEY)
            if not snapshot or snapshot.get("service_account") or not await _administers(request):
                raise HTTPException(
                    403, "Selecting a Routine service account or changing its work requires an administrator"
                )
            if name and name not in getattr(agent_os._authz_role_store, "service_accounts", {}):
                raise HTTPException(422, f"Unknown Routine service account {name!r}")
        declared_account = previous.get("declared_account")
        source: Literal["api", "deployment"] = "api"
        if (selected and name and name == declared_account) or (
            not selected and previous.get("source") == "deployment"
        ):
            source = "deployment"
        if name or (selected and schedule.user_id != resolve_run_user_id(request)):
            # Approval to assign an account never lends the administrator's personal grants to its owner.
            schedule.payload = {**(payload or {}), AUTHORIZATION_KEY: {"context": {"principal_id": schedule.user_id}}}
        await _check_reporting(request, schedule.payload, name)
        return binding_payload(
            schedule,
            name,
            source,
            declared_account=declared_account,
            previously_declared="declared_account" in previous,
            needs_adoption=bool(previous.get("account") and not previous.get("work") and not selected),
        )

    async def _owner_scope(request: Request) -> Optional[str]:
        """The owner the caller's schedules are filtered to. None for a caller who sees every schedule.

        User isolation drops the filter for the admin scope on a token. An administrator by a stored
        role has no such scope, and would not find Company automation or another person's schedule to stop.
        """
        owner = get_scoped_user_id(request)
        if owner is None or agent_os is None or managed_by == "company":
            return owner
        if not getattr(request.state, "authenticated", False):
            # With no sign-in the caller only declares who they are, and stays filtered to that user.
            return owner
        from agno.os.router import _caller_is_admin

        return None if await _caller_is_admin(agent_os, request) else owner

    async def _require_changeable(
        existing: Dict[str, Any], request: Request, action: Literal["update", "delete", "enable", "disable", "trigger"]
    ) -> None:
        """Refuse a change to a schedule that Company manages, with what does work.

        A Routine is changed through /company/routines. Company automation is the built-in hourly
        schedule: it is only paused and resumed. An administrator can also pause, resume and delete a
        Routine here, and pause and resume Company automation, so that no schedule is left running
        with nobody able to stop it.
        """
        from agno.db.schemas.scheduler import (
            COMPANY_AUTOMATION_SCHEDULE_ID,
            PROACTIVE_SCHEDULE_ID,
            _require_mutable_schedule,
        )

        if existing["id"] == PROACTIVE_SCHEDULE_ID:
            # Super Agent's proactive check is built in: paused, resumed and started by an administrator only.
            if action in ("update", "delete"):
                raise HTTPException(
                    409,
                    "Super Agent's proactive check can only be paused and resumed. Pause it with POST "
                    f"/schedules/{PROACTIVE_SCHEDULE_ID}/disable and resume it with POST "
                    f"/schedules/{PROACTIVE_SCHEDULE_ID}/enable. OSManager(proactive=...) sets when it runs.",
                )
            if not await _administers(request):
                raise HTTPException(
                    403, "Only an administrator can pause, resume or start Super Agent's proactive check"
                )
            if action == "trigger" and getattr(agent_os, "_goals_disabled", False):
                raise HTTPException(409, "Goals are off on this AgentOS, so proactive checks cannot run here")
            return
        if managed_by == "company" or existing.get("managed_by") != "company":
            try:
                _require_mutable_schedule(existing["id"])
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc))
            return
        automation = existing["id"] == COMPANY_AUTOMATION_SCHEDULE_ID
        pause_how = (
            f"Pause it with POST /schedules/{COMPANY_AUTOMATION_SCHEDULE_ID}/disable and resume it with "
            f"POST /schedules/{COMPANY_AUTOMATION_SCHEDULE_ID}/enable."
        )
        if action in ("update", "trigger") or (automation and action == "delete"):
            if automation:
                raise HTTPException(409, f"Company automation can only be paused and resumed. {pause_how}")
            raise HTTPException(409, "Company-managed schedules must be changed through /company/routines")
        if not await _administers(request):
            if automation:
                raise HTTPException(403, "Only an administrator can pause or resume Company automation")
            raise HTTPException(409, "Company-managed schedules must be changed through /company/routines")
        if action == "enable" and getattr(agent_os, "_routine_api_resume", None) is None:
            raise HTTPException(409, "Company is off on this AgentOS, so this schedule cannot run")

    # ------------------------------------------------------------------
    # Endpoints
    # ------------------------------------------------------------------

    @router.get("/schedules", response_model=PaginatedResponse[ScheduleResponse])
    async def list_schedules(
        request: Request,
        enabled: Optional[bool] = Query(None),
        limit: int = Query(100, ge=1, le=1000),
        page: int = Query(1, ge=1),
        _: bool = Depends(auth_dependency),
    ) -> PaginatedResponse[ScheduleResponse]:
        # ``None`` means no scoping (admin / isolation off); a string filters to that owner.
        scoped_user_id = await _owner_scope(request)
        schedules, total_count = await _db_call(
            "get_schedules", enabled=enabled, limit=limit, page=page, user_id=scoped_user_id
        )
        total_pages = (total_count + limit - 1) // limit if total_count > 0 else 0
        return PaginatedResponse(
            data=schedules,
            meta=PaginationInfo(
                page=page,
                limit=limit,
                total_pages=total_pages,
                total_count=total_count,
            ),
        )

    @router.post("/schedules", response_model=ScheduleResponse, status_code=201)
    async def create_schedule(
        body: ScheduleCreate,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> Dict[str, Any]:
        _check_scheduler_deps()
        from agno.scheduler.cron import next_run_for, validate_cron_expr, validate_timezone

        if not validate_cron_expr(body.cron_expr):
            raise HTTPException(status_code=422, detail=f"Invalid cron expression: {body.cron_expr}")
        if not validate_timezone(body.timezone):
            raise HTTPException(status_code=422, detail=f"Invalid timezone: {body.timezone}")
        await _require_endpoint_permission(request, body.endpoint, body.method, payload=body.payload)

        # A schedule aimed at an archived component can only 404 at fire time:
        # refuse the create instead of accepting an armed dead schedule.
        # Identical predicate to the Studio tool (SchedulerTools.create_schedule).
        from agno.tools.scheduler import aarchived_endpoint_refusal, adraft_endpoint_refusal

        # Owner the schedule to the caller, falling back to the unscoped JWT sub so
        # admin-created schedules still carry a creator id.
        scoped_user_id = get_scoped_user_id(request)

        # Scoped to the caller: an unscoped probe answers "archived" for another
        # owner's component and "fine" for an id that does not exist, which tells
        # the caller the component exists.
        refusal = await aarchived_endpoint_refusal(os_db, body.endpoint, user_id=scoped_user_id)
        if refusal is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot create schedule '{body.name}': its target "
                f"{refusal[0]} '{refusal[1]}' is archived. Restore the component first.",
            )

        # A schedule fires the live published version, so a draft-only target
        # would 404 on every tick. StudioTools.create_schedule already refuses
        # this; the REST surface must refuse it identically.
        draft_target = await adraft_endpoint_refusal(
            os_db, body.endpoint, user_id=scoped_user_id, is_code_defined=is_code_defined
        )
        if draft_target is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot create schedule '{body.name}': its target "
                f"{draft_target[0]} '{draft_target[1]}' has no published version. Publish it first.",
            )
        creator_user_id = scoped_user_id or getattr(request.state, "user_id", None)
        # Neither owner is safe for the executor's identity: stamping it misattributes every
        # fired run, leaving it unowned hands the schedule the executor's unscoped reach.
        from agno.os.auth import INTERNAL_SCHEDULER_USER_ID

        if creator_user_id == INTERNAL_SCHEDULER_USER_ID:
            raise HTTPException(status_code=403, detail="The scheduler executor may not own a schedule")

        payload = body.payload
        if managed_by == "company":
            from agno.company.routines import _stamp_auto_accept

            payload = await _stamp_auto_accept(request, payload, agent_os)
        elif payload:
            # Only the Routine API and the deployment's own declarations write a Company grant.
            payload = {key: value for key, value in payload.items() if key != "_agno_company_acceptance"}

        # Deferred retries address the creator's name bucket even when reads are unscoped.
        existing = await _db_call(
            "get_schedule_by_name", body.name, user_id=creator_user_id if defer_activation else scoped_user_id
        )
        if existing is not None:
            from agno.run.authorization import AUTHORIZATION_KEY

            # Recover only the identical unfinished request, never a paused or edited schedule.
            stored_payload = existing.get("payload") or {}
            expected = body.model_dump()
            observed = {key: existing.get(key) for key in expected}
            generated_keys = {pending_key, AUTHORIZATION_KEY}
            if managed_by == "company":
                generated_keys.add("_agno_company_acceptance")
            observed["payload"] = {key: value for key, value in stored_payload.items() if key not in generated_keys}
            expected["payload"] = {key: value for key, value in (payload or {}).items() if key not in generated_keys}
            if defer_activation and stored_payload.get(pending_key) is True:
                # An unfinished 3.3.0 API create predates the origin field. The pending marker identifies its caller origin.
                stored_metadata = stored_payload.get("metadata") or {}
                observed["payload"]["metadata"] = {"routine_origin": "caller", **stored_metadata}
            if (
                defer_activation
                and stored_payload.get(pending_key) is True
                and not existing["enabled"]
                and existing.get("managed_by") == managed_by
                and existing.get("user_id") == creator_user_id
                and observed == expected
            ):
                # The retry reauthorizes the same request; retain current human grants,
                # not the credentials saved by an interrupted creation.
                result = await _db_call(
                    "update_schedule",
                    existing["id"],
                    user_id=creator_user_id,
                    expected_routine=routine_write_condition(existing),
                    payload={**(await _stamp_run({**existing, "payload": payload}, request) or {}), pending_key: True},
                )
                if result is None:
                    raise HTTPException(status_code=500, detail="Failed to recover schedule")
                return result
            raise HTTPException(status_code=409, detail=f"Schedule with name '{body.name}' already exists")

        next_run_at = next_run_for(body.cron_expr, body.timezone)
        now = int(time.time())

        schedule_dict: Dict[str, Any] = {
            "id": str(uuid4()),
            "name": body.name,
            "description": body.description,
            "method": body.method,
            "endpoint": body.endpoint,
            "payload": payload,
            "cron_expr": body.cron_expr,
            "timezone": body.timezone,
            "timeout_seconds": body.timeout_seconds,
            "max_retries": body.max_retries,
            "retry_delay_seconds": body.retry_delay_seconds,
            "enabled": not defer_activation,
            "next_run_at": None if defer_activation else next_run_at,
            "locked_by": None,
            "locked_at": None,
            "user_id": creator_user_id,
            "created_at": now,
            "updated_at": None,
        }

        if defer_activation:
            schedule_dict["payload"] = {**(schedule_dict["payload"] or {}), pending_key: True}
        if managed_by is not None:
            from agno.db.schemas.scheduler import RUN_ENDPOINT_RE

            target = RUN_ENDPOINT_RE.fullmatch(body.endpoint)
            if target is None:
                raise HTTPException(status_code=422, detail="Managed routines require a run target")
            schedule_dict.update(
                managed_by=managed_by, target_type=target.group(1).rstrip("s"), target_id=target.group(2)
            )
        schedule_dict["payload"] = await _stamp_run(schedule_dict, request)
        try:
            result = await _db_call("create_schedule", schedule_dict)
        except Exception as e:
            # The name check above races under concurrent creates; the DB's unique
            # (user_id, name) backstop turns the loser into an integrity error,
            # which maps to the same 409 the check itself produces.
            if is_unique_violation(e):
                raise HTTPException(status_code=409, detail=f"Schedule with name '{body.name}' already exists")
            raise
        if result is None:
            raise HTTPException(status_code=500, detail="Failed to create schedule")
        return result

    @router.get("/schedules/{schedule_id}", response_model=ScheduleResponse)
    async def get_schedule(
        schedule_id: str,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> Dict[str, Any]:
        owner = await _owner_scope(request)
        schedule = await _db_call("get_schedule", schedule_id, user_id=None if company_reads else owner)
        if schedule is None or (company_reads and schedule.get("managed_by") != "company"):
            raise HTTPException(status_code=404, detail="Schedule not found")
        return schedule

    @router.patch("/schedules/{schedule_id}", response_model=ScheduleResponse)
    async def update_schedule(
        schedule_id: str,
        body: ScheduleUpdate,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> Dict[str, Any]:
        scoped_user_id = get_scoped_user_id(request)
        # Company Routines are shared records, so their writes do not filter by the caller.
        owner_filter = None if managed_by == "company" else scoped_user_id
        existing = await _db_call("get_schedule", schedule_id, user_id=owner_filter)
        if existing is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        await _require_changeable(existing, request, "update")

        updates = body.model_dump(exclude_unset=True)
        if body._routine_before is not None and body._routine_before != routine_write_condition(existing):
            raise HTTPException(409, "Routine changed during this edit. Read it again and retry.")
        if not updates:
            return existing

        # Re-check when the target changes, so a schedule can't be repointed at a component
        # the caller may not run.
        execution_changed = any(key in updates for key in ("endpoint", "method", "payload"))
        if managed_by == "company" and "payload" in updates and not {"endpoint", "method"}.intersection(updates):
            from agno.company.routines import _only_turns_auto_accept_off

            # Turning auto_accept off grants nothing, so the Routine keeps the run authority it had.
            execution_changed = not _only_turns_auto_accept_off(existing.get("payload"), updates["payload"])
        execution_changed = execution_changed or body._binding_selected
        if execution_changed:
            await _require_endpoint_permission(
                request,
                updates.get("endpoint", existing["endpoint"]),
                updates.get("method", existing.get("method") or "POST"),
                payload=updates.get("payload", existing.get("payload")),
            )

        # Repointing at an archived component is refused for the same reason
        # creating against one is: the schedule could only 404 at fire time.
        if "endpoint" in updates:
            from agno.db.schemas.scheduler import _schedule_endpoint_targets
            from agno.tools.scheduler import aarchived_endpoint_refusal, adraft_endpoint_refusal

            try:
                updates.update(_schedule_endpoint_targets(existing.get("managed_by"), updates["endpoint"]))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            refusal = await aarchived_endpoint_refusal(os_db, updates["endpoint"], user_id=scoped_user_id)
            if refusal is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot repoint schedule '{existing.get('name') or schedule_id}' at "
                    f"{refusal[0]} '{refusal[1]}': it is archived. Restore the component first.",
                )
            draft_target = await adraft_endpoint_refusal(
                os_db, updates["endpoint"], user_id=scoped_user_id, is_code_defined=is_code_defined
            )
            if draft_target is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Cannot repoint schedule '{existing.get('name') or schedule_id}' at "
                    f"{draft_target[0]} '{draft_target[1]}': it has no published version. Publish it first.",
                )

        # Validate cron/timezone if changing
        cron_changed = "cron_expr" in updates or "timezone" in updates
        if cron_changed:
            _check_scheduler_deps()
            from agno.scheduler.cron import is_on_demand, next_run_for, validate_cron_expr, validate_timezone

            new_cron = updates.get("cron_expr", existing["cron_expr"])
            new_tz = updates.get("timezone", existing["timezone"])
            if not validate_cron_expr(new_cron):
                raise HTTPException(status_code=422, detail=f"Invalid cron expression: {new_cron}")
            if not validate_timezone(new_tz):
                raise HTTPException(status_code=422, detail=f"Invalid timezone: {new_tz}")
            if existing.get("enabled", True) or is_on_demand(new_cron):
                updates["next_run_at"] = next_run_for(new_cron, new_tz)

        # Validate name uniqueness within the caller's scope if name is changing.
        # The pre-check scopes to the caller, but the row was stamped with the
        # creator's id, so with isolation off (scoped_user_id=None) it can miss a
        # collision the DB's unique index still enforces. Map that integrity error
        # to the same 409 rather than letting it surface as a 500.
        renaming = "name" in updates and updates["name"] != existing["name"]
        if renaming:
            dup = await _db_call("get_schedule_by_name", updates["name"], user_id=scoped_user_id)
            if dup is not None:
                raise HTTPException(status_code=409, detail=f"Schedule with name '{updates['name']}' already exists")

        if existing.get("managed_by") == "company" and "payload" in updates:
            from agno.company.routines import _stamp_auto_accept

            updates["payload"] = await _stamp_auto_accept(
                request, updates["payload"], agent_os, stored=existing.get("payload")
            )
        elif updates.get("payload"):
            updates["payload"] = {k: v for k, v in updates["payload"].items() if k != "_agno_company_acceptance"}

        # Timing and descriptive edits must not replace the saved execution identity.
        # Only changes checked against the target above acquire the editor's authority.
        if execution_changed:
            updates["payload"] = await _stamp_run(
                {**existing, **updates}, request, existing=existing, selected=body._binding_selected
            )
        if body._routine_before is not None:
            updates["expected_routine"] = body._routine_before
        try:
            result = await _db_call("update_schedule", schedule_id, user_id=owner_filter, **updates)
        except Exception as e:
            if renaming and is_unique_violation(e):
                raise HTTPException(status_code=409, detail=f"Schedule with name '{updates['name']}' already exists")
            raise
        if result is None:
            if body._routine_before is not None:
                raise HTTPException(409, "Routine changed during this edit. Read it again and retry.")
            raise HTTPException(status_code=500, detail="Failed to update schedule")
        return result

    @router.delete("/schedules/{schedule_id}", status_code=204)
    async def delete_schedule(
        schedule_id: str,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> None:
        scoped_user_id = await _owner_scope(request)
        owner_filter = None if managed_by == "company" else scoped_user_id
        existing = await _db_call("get_schedule", schedule_id, user_id=owner_filter)
        if existing is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        await _require_changeable(existing, request, "delete")
        routine = managed_by != "company" and existing.get("managed_by") == "company"
        live_runs = getattr(agent_os, "_routine_api_live_runs", None)
        if routine and live_runs is not None and await live_runs(schedule_id, request):
            # Deleting the schedule deletes its runs, and cancel finds a live run through them.
            raise HTTPException(
                409, f"Wait for the run to stop, or cancel it with POST /company/routines/{schedule_id}/cancel"
            )
        deleted = await _db_call("delete_schedule", schedule_id, user_id=owner_filter)
        if not deleted:
            raise HTTPException(status_code=500, detail="Failed to delete schedule")
        metadata = (existing.get("payload") or {}).get("metadata") if routine else None
        goal_id = metadata.get("goal_id") if isinstance(metadata, dict) else None
        company_db = getattr(agent_os, "_company_db", None)
        if goal_id and company_db is not None:
            # A deleted Routine leaves its Goal's list of Routines, as it does through the Routine API.
            from agno.company.execution import _call
            from agno.company.manager import AsyncCompanyManager, CompanyManager
            from agno.db.base import AsyncBaseDb

            company = (
                AsyncCompanyManager(company_db) if isinstance(company_db, AsyncBaseDb) else CompanyManager(company_db)
            )
            await _call(company, "_unlink_routine", goal_id, schedule_id)

    @router.post("/schedules/{schedule_id}/enable", response_model=ScheduleStateResponse)
    async def enable_schedule(
        schedule_id: str,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> Dict[str, Any]:
        scoped_user_id = await _owner_scope(request)
        owner_filter = None if managed_by == "company" else scoped_user_id
        existing = await _db_call("get_schedule", schedule_id, user_id=owner_filter)
        if existing is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        await _require_changeable(existing, request, "enable")
        from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID

        if managed_by != "company" and existing.get("managed_by") == "company":
            if schedule_id != COMPANY_AUTOMATION_SCHEDULE_ID:
                # A Routine runs only with an active Goal and an executor that exists. Its own resume checks both.
                return await agent_os._routine_api_resume(schedule_id, request)
            # Company automation is built in and only an administrator gets this far. The endpoint check
            # below would ask for the admin scope on the token, which an admin role in the store does not put there.
        else:
            # Re-arming puts the endpoint back on the poller, so it needs the same permission as creating it.
            await _require_endpoint_permission(
                request, existing["endpoint"], existing.get("method") or "POST", payload=existing.get("payload")
            )

        # A schedule aimed at an archived component can only 404 at fire time;
        # refuse the re-arm until the component is restored. Identical
        # predicate to the Studio tool (SchedulerTools.enable_schedule).
        from agno.db.schemas.scheduler import Schedule
        from agno.tools.scheduler import aarchived_target_refusal, adraft_target_refusal, endpoint_drift_refusal

        existing_schedule = Schedule.from_dict(existing)
        refusal = await aarchived_target_refusal(os_db, existing_schedule, user_id=scoped_user_id)
        if refusal is not None:
            target_type, target_id = refusal
            raise HTTPException(
                status_code=409,
                detail=f"Cannot enable schedule '{existing.get('name') or schedule_id}': its target "
                f"{target_type} '{target_id}' is archived. Restore the component first.",
            )

        draft_target = await adraft_target_refusal(
            os_db, existing_schedule, user_id=scoped_user_id, is_code_defined=is_code_defined
        )
        if draft_target is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot enable schedule '{existing.get('name') or schedule_id}': its target "
                f"{draft_target[0]} '{draft_target[1]}' has no published version. Publish it first.",
            )

        # A drift-disabled row re-arms only once its endpoint matches its
        # provenance target again; otherwise it just fails on the next tick.
        drift = endpoint_drift_refusal(existing_schedule)
        if drift is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot enable schedule '{existing.get('name') or schedule_id}': it was disabled "
                f"because its endpoint no longer matches its target ({drift}). "
                "Repoint the endpoint back at the target first.",
            )

        _check_scheduler_deps()
        from agno.scheduler.cron import next_run_for

        next_run_at = next_run_for(existing["cron_expr"], existing.get("timezone", "UTC"))
        updates: Dict[str, Any] = {"enabled": True, "next_run_at": next_run_at}
        if managed_by == "company":
            if ((existing.get("payload") or {}).get("metadata") or {}).get("deleted_at") is not None:
                raise HTTPException(409, "Restore the archived Routine before resuming it.")
            updates["expected_routine"] = routine_write_condition(existing)
        if defer_activation and pending_key in (existing.get("payload") or {}):
            # Activation and completion of creation are one scheduler storage update.
            updates["payload"] = {key: value for key, value in existing["payload"].items() if key != pending_key}
        result = await _db_call("update_schedule", schedule_id, user_id=owner_filter, **updates)
        if result is None:
            if "expected_routine" in updates:
                raise HTTPException(409, "Routine changed during this edit. Read it again and retry.")
            raise HTTPException(status_code=500, detail="Failed to enable schedule")
        log_info(f"Schedule '{existing.get('name', schedule_id)}' enabled (next_run_at={next_run_at})")
        return result

    @router.post("/schedules/{schedule_id}/disable", response_model=ScheduleStateResponse)
    async def disable_schedule(
        schedule_id: str,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> Dict[str, Any]:
        scoped_user_id = await _owner_scope(request)
        owner_filter = None if managed_by == "company" else scoped_user_id
        existing = await _db_call("get_schedule", schedule_id, user_id=owner_filter)
        if existing is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        await _require_changeable(existing, request, "disable")
        from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID, PROACTIVE_SCHEDULE_ID

        updates: Dict[str, Any] = {"enabled": False}
        if schedule_id in (COMPANY_AUTOMATION_SCHEDULE_ID, PROACTIVE_SCHEDULE_ID):
            # A pause by a person carries no reason. Startup turns a built-in schedule back on only when
            # its reason says AgentOS switched it off, so this pause stays across a restart.
            updates["disabled_reason"] = None
        if defer_activation and pending_key in (existing.get("payload") or {}):
            # An explicit pause overrides automatic recovery of an interrupted creation.
            updates["expected_routine"] = routine_write_condition(existing)
            updates["payload"] = {key: value for key, value in existing["payload"].items() if key != pending_key}
        result = await _db_call("update_schedule", schedule_id, user_id=owner_filter, **updates)
        if result is None:
            if "expected_routine" in updates:
                raise HTTPException(409, "Routine changed during this edit. Read it again and retry.")
            raise HTTPException(status_code=500, detail="Failed to disable schedule")
        log_info(f"Schedule '{existing.get('name', schedule_id)}' disabled")
        return result

    if agent_os is not None and managed_by is None:
        # Super Agent's chat tools pause, resume and delete a schedule through these, as the chatting person.
        agent_os._schedule_api_disable = disable_schedule
        agent_os._schedule_api_enable = enable_schedule
        agent_os._schedule_api_delete = delete_schedule

    @router.post("/schedules/{schedule_id}/trigger", response_model=ScheduleRunResponse)
    async def trigger_schedule(
        schedule_id: str,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> Dict[str, Any]:
        from agno.db.schemas.scheduler import PROACTIVE_SCHEDULE_ID

        company_trigger = managed_by == "company"
        owner = get_scoped_user_id(request)
        # The proactive check has no owner: it is found for anyone, and only an administrator starts it.
        unowned = company_trigger or schedule_id == PROACTIVE_SCHEDULE_ID
        existing = await _db_call("get_schedule", schedule_id, user_id=None if unowned else owner)
        if existing is None or (company_trigger and existing.get("managed_by") != "company"):
            raise HTTPException(status_code=404, detail="Schedule not found")
        await _require_changeable(existing, request, "trigger")

        if not existing.get("enabled", True):
            raise HTTPException(status_code=409, detail="Schedule is disabled")

        # Firing runs the endpoint under the internal service token, so re-check the caller's own permission.
        await _require_endpoint_permission(
            request, existing["endpoint"], existing.get("method") or "POST", payload=existing.get("payload")
        )

        from agno.company.routine_binding import stored_binding
        from agno.db.schemas.scheduler import Schedule

        account = (
            stored_binding(Schedule.from_dict(existing)).get("account")
            if company_trigger and agent_os.authorization
            else None
        )
        if company_trigger and not account:
            # A manual Company run without a service account uses and records the caller's authority. Keep the
            # saved owner and authority intact for future scheduled executions. A
            # caller with no identity (auth disabled) keeps the saved owner.
            existing = {
                **existing,
                "user_id": resolve_run_user_id(request) or existing.get("user_id"),
                "payload": stamp_authorization(existing.get("payload")),
            }

        executor = getattr(request.app.state, "scheduler_executor", None)
        if executor is not None:
            from agno.db.schemas.scheduler import RoutineDispatchChanged

            try:
                return await executor.execute(existing, os_db, release_schedule=False)
            except RoutineDispatchChanged as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

        raise HTTPException(status_code=503, detail="Scheduler is not running")

    @router.get("/schedules/{schedule_id}/runs", response_model=PaginatedResponse[ScheduleRunResponse])
    async def list_schedule_runs(
        schedule_id: str,
        request: Request,
        limit: int = Query(100, ge=1, le=1000),
        page: int = Query(1, ge=1),
        _: bool = Depends(auth_dependency),
    ) -> PaginatedResponse[ScheduleRunResponse]:
        scoped_user_id = get_scoped_user_id(request)
        if company_reads:
            scoped_user_id = None
        existing = await _db_call("get_schedule", schedule_id, user_id=scoped_user_id)
        if existing is None or (company_reads and existing.get("managed_by") != "company"):
            raise HTTPException(status_code=404, detail="Schedule not found")
        runs, total_count = await _db_call(
            "get_schedule_runs", schedule_id, limit=limit, page=page, user_id=scoped_user_id
        )
        total_pages = (total_count + limit - 1) // limit if total_count > 0 else 0
        return PaginatedResponse(
            data=runs,
            meta=PaginationInfo(
                page=page,
                limit=limit,
                total_pages=total_pages,
                total_count=total_count,
            ),
        )

    @router.get("/schedules/{schedule_id}/runs/{run_id}", response_model=ScheduleRunResponse)
    async def get_schedule_run(
        schedule_id: str,
        run_id: str,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> Dict[str, Any]:
        run = await _db_call("get_schedule_run", run_id, user_id=get_scoped_user_id(request))
        if run is None or run.get("schedule_id") != schedule_id:
            raise HTTPException(status_code=404, detail="Schedule run not found")
        return run

    return router
