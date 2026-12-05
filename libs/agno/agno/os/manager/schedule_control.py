"""Super Agent pauses, resumes and deletes schedules, and runs a Routine, for the person in chat.

Every change goes through the handler of the API route that makes it, as the chatting person. The
rules are the API's: a person changes their own schedules, a person with the Routine permissions
pauses, resumes and runs a Routine, and an administrator pauses, resumes and deletes any schedule and
pauses and resumes Company automation. A refusal says why, and what works.
"""

import asyncio
import re
import time
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Set, Tuple
from weakref import ReferenceType, ref

from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID, Schedule
from agno.run import RunContext
from agno.tools.company import _OptionalString
from agno.tools.toolkit import Toolkit
from agno.utils.log import log_error

# What a person is told when Company automation is paused. The Scheduler page says the same.
AUTOMATION_PAUSED_EFFECT = (
    "While Company automation is paused, nothing happens on its own in Company: Ready Tasks that nobody started are not "
    "started, Tasks a Routine proposed are not accepted by auto-accept, and Projects are not completed by "
    "auto-accept. Routines still run on their own schedules and propose work, and people can still accept "
    "and start Tasks."
)
_ADMIN_ONLY = "Only an administrator can {action} it. Ask an administrator to ask here."
# Words a person adds when they name a Routine. Its name need not hold them.
_ADDED_WORDS = {"the", "a", "an", "my", "our", "routine", "routines"}
_ADDED_WORDS |= {"hourly", "daily", "nightly", "weekly", "monthly", "quarterly", "yearly"}
# How long run_routine waits for AgentOS to record the run it started.
RUN_START_WAIT_SECONDS = 10.0


def _log_failure(run: "asyncio.Task[Any]") -> None:
    error = None if run.cancelled() else run.exception()
    if error is not None:
        log_error(f"{run.get_name()} failed after run_routine had answered: {error!r}")


@dataclass(frozen=True)
class _Caller:
    agent_os: Any
    app: Any
    authority: Any
    user_id: Optional[str]
    scoped: Optional[str]
    admin: bool

    def visible(self, schedule: Schedule) -> bool:
        if self.agent_os._manager_app is None and _kind(schedule) == "person":
            return schedule.user_id == self.user_id
        shared_routine = (
            schedule.managed_by == "company"
            and schedule.id != COMPANY_AUTOMATION_SCHEDULE_ID
            and self.agent_os._routine_api_pause is not None
        )
        return self.scoped is None or schedule.user_id == self.scoped or shared_routine


@dataclass(frozen=True)
class _Route:
    route: str
    base: str
    routine: bool

    @classmethod
    def for_schedule(cls, agent_os: Any, schedule: Schedule, action: str) -> "_Route":
        routine = _kind(schedule) == "routine" and agent_os._routine_api_pause is not None
        plain = {"pause": "disable", "resume": "enable", "delete": "delete", "trigger": "trigger"}
        route = action if routine else plain[action]
        base = f"/company/routines/{schedule.id}" if routine else f"/schedules/{schedule.id}"
        return cls(route, base, routine)

    @property
    def method_path(self) -> Tuple[str, str]:
        return ("DELETE", self.base) if self.route == "delete" else ("POST", f"{self.base}/{self.route}")


def _kind(schedule: Schedule) -> str:
    """automation, routine (a Company Routine with a Goal), company (Company's, with no Goal) or person."""
    if schedule.id == COMPANY_AUTOMATION_SCHEDULE_ID:
        return "automation"
    if schedule.managed_by != "company":
        return "person"
    return "routine" if _goal_id(schedule) else "company"


def _goal_id(schedule: Schedule) -> Optional[str]:
    if schedule.managed_by != "company":
        return None
    metadata = (schedule.payload or {}).get("metadata")
    goal_id = metadata.get("goal_id") if isinstance(metadata, dict) else None
    return goal_id if isinstance(goal_id, str) and goal_id else None


def _routine_name(schedule: Schedule) -> str:
    goal_id = _goal_id(schedule)
    return schedule.name.removeprefix(goal_id + ".") if goal_id else schedule.name


def _archived(schedule: Schedule) -> bool:
    metadata = (schedule.payload or {}).get("metadata")
    return isinstance(metadata, dict) and metadata.get("deleted_at") is not None


def _paused_by(schedule: Schedule) -> str:
    """What paused a schedule, as far as it is stored."""
    reason = schedule.disabled_reason or ""
    if reason == "company_goal_archived":
        return "AgentOS paused it when its Goal was archived."
    if reason.startswith("target_archived:"):
        return "AgentOS paused it when its executor was archived."
    if reason.startswith("endpoint_drift:"):
        return "AgentOS paused it because its endpoint no longer matches its executor."
    if reason:
        return f"AgentOS paused it: {reason}."
    return "A person paused it, or it was created paused. AgentOS does not store who."


class ScheduleControlTools(Toolkit):
    """Pause, resume or delete one schedule, or run one Routine, named by ID or by name."""

    def __init__(self, agent_os: Any):
        self._agent_os: ReferenceType[Any] = ref(agent_os)
        names = ["pause_schedule", "resume_schedule", "delete_schedule"]
        if getattr(agent_os, "_company_db", None) is not None:
            names.append("run_routine")
        super().__init__(
            name="schedule_control",
            tools=[getattr(self, name) for name in names],
            async_tools=[(getattr(self, "a" + name), name) for name in names],
            # A deleted schedule and its run history cannot be brought back, so the person confirms it.
            requires_confirmation_tools=["delete_schedule"],
        )

        for functions in (self.functions, self.async_functions):
            functions["delete_schedule"].prepare_confirmation = self._prepare_delete

    # ------------------------------------------------------------------ the person and their rights

    async def _person(self, run_context: Any, operation: str) -> _Caller:
        """The OS, its app, and the chatting person's authority and identity. Raises for every other caller."""
        from agno.company.routines import _person_request
        from agno.os.auth import _authorization_enforced
        from agno.os.manager.company_tasks import _run_context_identity, _unsigned
        from agno.os.middleware.user_scope import get_scoped_user_id
        from agno.tools.company import _require_human_creation

        agent_os = self._agent_os()
        if agent_os is None:
            raise LookupError("The Scheduler API is not running here")
        # Direct manager.run()/arun() has no serving lifespan. Use the same configured
        # routes and policies without starting workers or the scheduler.
        app = agent_os._manager_app or agent_os._schedule_app or agent_os.get_app()
        if agent_os._schedule_api_disable is None:
            raise LookupError("The Scheduler API is not running here")
        _require_human_creation(run_context, operation)
        authority, user_id = _run_context_identity(run_context)

        if _unsigned(agent_os, authority, user_id) or (authority is None and _authorization_enforced(app)):
            raise PermissionError(f"A signed-in person is required to {operation}")
        request = _person_request(app, authority, user_id, "POST", "/schedules")
        admin = await self._administers(agent_os, app, request)
        scoped = None if request.state.authenticated and admin else get_scoped_user_id(request)
        return _Caller(agent_os, app, authority, user_id, scoped, admin)

    @staticmethod
    async def _administers(agent_os: Any, app: Any, request: Any) -> bool:
        """The Scheduler API's own rule for who may stop any schedule."""
        from agno.os.auth import _authorization_enforced
        from agno.os.middleware.user_scope import caller_is_admin
        from agno.os.router import _caller_is_admin

        if caller_is_admin(request) or not _authorization_enforced(app):
            return True
        # An administrator can also hold the admin scope through a stored role, with none on the token.
        return await _caller_is_admin(agent_os, request)

    @staticmethod
    async def _denied_scopes(app: Any, authority: Any, method: str, path: str) -> List[str]:
        """Check the same route policies as HTTP, using the chat caller's effective identity."""
        from agno.os.auth import _authorization_middlewares
        from agno.os.middleware.jwt import _route_action
        from agno.os.scopes import AgentOSScope, get_required_scopes_for_route, get_resource_context_from_path

        if authority is None:
            return []
        resource, resource_id = get_resource_context_from_path(path)
        policies = [
            (mw.cls._route_scope_mappings(mw.kwargs.get("scope_mappings")), mw.kwargs.get("admin_scope"))
            for mw in _authorization_middlewares(app)
        ]
        for mappings, admin_scope in policies or [(app.state.scope_mappings, authority.context.admin_scope)]:
            scopes = get_required_scopes_for_route(mappings, method, path)
            ctx = replace(
                authority.context,
                resource_type=resource,
                resource_id=resource_id,
                action=_route_action(scopes),
                admin_scope=admin_scope or AgentOSScope.ADMIN.value,
            )
            if scopes and not await authority.aauthorizes_route(ctx, scopes):
                return scopes
        return []

    async def _goal_names(self, agent_os: Any, schedules: List[Schedule]) -> Dict[str, Dict[str, Any]]:
        from agno.company.execution import _call

        company_db = getattr(agent_os, "_company_db", None)
        goals: Dict[str, Dict[str, Any]] = {}
        if company_db is None:
            return goals
        for goal_id in {_goal_id(schedule) for schedule in schedules} - {None}:
            try:
                goal = await _call(company_db, "get_goal", goal_id, include_deleted=True)
            except Exception as exc:
                raise LookupError("Could not read the Routine's Goal. Try again.") from exc
            if goal is not None:
                goals[str(goal_id)] = goal
        return goals

    @staticmethod
    def _another_users(schedule: Schedule, user_id: Any) -> bool:
        """Whether this is a person's schedule and that person is not the one asking."""
        return _kind(schedule) == "person" and bool(schedule.user_id) and schedule.user_id != user_id

    @staticmethod
    def _own_or_companys(schedule: Schedule, user_id: Any) -> bool:
        """Whether the person asking owns this schedule, or Company manages it. A schedule with no owner is neither."""
        return _kind(schedule) != "person" or (bool(schedule.user_id) and schedule.user_id == user_id)

    @classmethod
    def _label(cls, schedule: Schedule, goals: Dict[str, Dict[str, Any]], user_id: Any = None) -> str:
        """What the schedule is called in an answer. Another user's schedule is named with its owner."""
        kind = _kind(schedule)
        if kind == "automation":
            return "Company automation, the built-in hourly schedule"
        if kind == "company":
            return f"Company schedule '{schedule.name}', which names no Goal"
        if kind == "routine":
            goal = goals.get(str(_goal_id(schedule)))
            if goal is None:
                return f"Routine '{_routine_name(schedule)}', whose Goal is not stored"
            archived = ", which is archived" if goal.get("deleted_at") is not None else ""
            return f"Routine '{_routine_name(schedule)}' of Goal '{goal['name']}'{archived}"
        if cls._another_users(schedule, user_id):
            return f"user {schedule.user_id}'s schedule '{schedule.name}'"
        return f"schedule '{schedule.name}'"

    @staticmethod
    def _spoken(name: str) -> str:
        return re.sub(r"[\s-]+", " ", name.casefold()).strip()

    @staticmethod
    def _meant(given: str, routines: List[Schedule]) -> List[Schedule]:
        """The Routines a person means by words that are no Routine's exact name.

        "The weekly AgentOS maintenance Routine" means agentos-maintenance: every word said is in
        the name, apart from words a person adds, such as "the", "weekly" and "Routine". Several
        Routines can fit. Those whose names hold the most of what was said are kept, and of those
        the ones whose whole name was said. More than one is left for the person to choose from.
        """

        def words(text: str) -> Set[str]:
            return set(re.findall(r"[^\W_]+", text.casefold()))

        said = words(given)
        needed = said - _ADDED_WORDS
        named = [(routine, words(_routine_name(routine))) for routine in routines]
        named = [(routine, name) for routine, name in named if needed and needed <= name]
        if not named:
            return []
        most = max(len(said & name) for _, name in named)
        named = [(routine, name) for routine, name in named if len(said & name) == most]
        whole = [routine for routine, name in named if name <= said]
        return whole or [routine for routine, _ in named]

    @staticmethod
    def _owner(schedule: Schedule) -> Tuple[str, Optional[str]]:
        if schedule.managed_by == "company":
            return "company", _goal_id(schedule)
        return "person", schedule.user_id

    async def _find(
        self, caller: _Caller, given: str, action: str, *, id_only: bool = False
    ) -> Tuple[Schedule, _Route, bool, List[str]]:
        from agno.scheduler import ScheduleManager

        manager = ScheduleManager(caller.agent_os.db)
        identifier = given.strip()
        row = await manager.aget(identifier)
        by_name = row is None
        if row is not None:
            matches = [row] if caller.visible(row) else []
        elif id_only:
            matches = []
        else:
            try:
                schedules = await manager.alist_all()
            except Exception as exc:
                raise LookupError("Could not read the schedule list. Try again.") from exc
            if action == "trigger":
                # Only a schedule Company manages is a Routine. A name does not mean an archived one.
                schedules = [s for s in schedules if _kind(s) in ("routine", "company") and not _archived(s)]
            spoken = self._spoken(given)
            matches = [
                s
                for s in schedules
                if caller.visible(s)
                and (
                    given in (s.name, _routine_name(s))
                    or spoken
                    and spoken in (self._spoken(s.name), self._spoken(_routine_name(s)))
                )
            ]
            if action == "trigger" and not matches:
                matches = self._meant(given, [s for s in schedules if caller.visible(s) and _kind(s) == "routine"])
        if action == "trigger":
            matches = [s for s in matches if _kind(s) in ("routine", "company")]

        accessible = []
        for schedule in matches:
            route = _Route.for_schedule(caller.agent_os, schedule, action)
            denied = await self._denied_scopes(caller.app, caller.authority, *route.method_path)
            kind = _kind(schedule)
            restricted = (kind in ("automation", "company") and not caller.admin) or (
                (kind == "automation" and action == "delete") or (kind == "company" and action == "resume")
            )
            if denied or restricted:
                read_path = route.base
                if kind == "company" and caller.agent_os._routine_api_pause is not None:
                    read_path = f"/company/routines/{schedule.id}"
                elif (
                    read_path.startswith("/schedules/")
                    and caller.scoped is not None
                    and schedule.user_id != caller.scoped
                ):
                    continue
                if await self._denied_scopes(caller.app, caller.authority, "GET", read_path):
                    continue
            accessible.append((schedule, route, by_name, denied))
        if by_name:
            exact = [item for item in accessible if given in (item[0].name, _routine_name(item[0]))]
            if exact:
                preferred = [item for item in exact if self._own_or_companys(item[0], caller.user_id)]
                best = preferred or exact
                # Respect literal spelling within an owner's schedules. Across owners, a
                # different spelling can still be how the caller says their own schedule.
                owners = {self._owner(item[0]) for item in best}
                other_owners = [
                    item
                    for item in accessible
                    if item not in exact and (len(owners) > 1 or self._owner(item[0]) not in owners)
                ]
                accessible = best + other_owners
        if len(accessible) == 1:
            return accessible[0]
        if not accessible:
            noun = "Routine" if action == "trigger" else "schedule"
            raise LookupError(
                f"no {noun} has the ID or the name '{given}' that you can access. Ask the person for its ID."
            )
        choices = [item[0] for item in accessible]
        goals = await self._goal_names(caller.agent_os, choices)
        listed = "; ".join(f"{s.id} is {self._label(s, goals, caller.user_id)}" for s in choices)
        if action == "trigger":
            raise ValueError(f"{len(choices)} Routines match '{given}': {listed}. Ask the person which one to run.")
        raise ValueError(f"{len(choices)} schedules are named '{given}': {listed}. Ask the person to choose one ID.")

    @staticmethod
    def _declaration_warning(agent_os: Any, schedule: Schedule, goals: Dict[str, Dict[str, Any]]) -> str:
        from agno.company.bootstrap import _declared_goal_id
        from agno.company.declarations import Goal

        goal_id = _goal_id(schedule)
        goal = goals.get(str(goal_id))
        if goal_id and (goal is None or goal.get("deleted_at") is None):
            for declaration in getattr(agent_os.company, "goals", ()):
                declared = declaration if isinstance(declaration, Goal) else Goal.model_validate(declaration)
                if _declared_goal_id(declared) == goal_id and any(
                    r.name == _routine_name(schedule) for r in declared.routines
                ):
                    return (
                        "The deployment declares this Routine and will recreate it at startup without its run history."
                    )
        return ""

    async def _prepare_delete(self, args: Dict[str, Any], run_context: Optional[RunContext]) -> Any:
        return await self._change(
            "delete", args.get("schedule_id", ""), run_context, confirmed_name=args.get("name") or None, prepare=True
        )

    async def _change(
        self,
        action: str,
        given: str,
        run_context: Any,
        confirmed_name: Optional[str] = None,
        *,
        prepare: bool = False,
        details: Optional[str] = None,
    ) -> Any:
        from fastapi import HTTPException

        from agno.company.routines import _person_request
        from agno.run.authorization import authorization_scope
        from agno.tools.agentos import _epoch_to_iso

        try:
            caller = await self._person(run_context, f"{action} a schedule")
            confirmed = action == "delete" and not prepare
            schedule, route, by_name, denied = await self._find(caller, given, action, id_only=confirmed)
            goals = await self._goal_names(caller.agent_os, [schedule])
            label, kind = self._label(schedule, goals, caller.user_id), _kind(schedule)
            what = f"{label} ({schedule.id})"
            if kind == "automation" and action == "delete":
                return (
                    "Not done: Company automation cannot be deleted. An administrator can pause it with pause_schedule."
                )
            if kind == "company" and action == "resume":
                return f"Not done: {what} names no Goal, so it cannot run. It can be paused or deleted."
            if kind in ("company", "automation") and not caller.admin:
                return f"Not done: {what} is managed by Company. {_ADMIN_ONLY.format(action=action)}"
            if denied:
                if route.routine and action == "delete" and denied == ["agent_os:admin"]:
                    pause = ""
                    if not await self._denied_scopes(caller.app, caller.authority, "POST", f"{route.base}/pause"):
                        pause = " You can pause it with pause_schedule."
                    return f"Not done: {what} is managed by Company. {_ADMIN_ONLY.format(action=action)}{pause}"
                return (
                    f"Not done: to {action} {what} you need the following permissions: {', '.join(denied)}. "
                    "Ask an administrator for access."
                )
            if action == "delete":
                warning = self._declaration_warning(caller.agent_os, schedule, goals)
                summary = f"Delete {label} and its run history."
                if kind == "person":
                    summary += f" Owner: {schedule.user_id or 'no user'}."
                if warning:
                    from agno.scheduler.cron import is_on_demand

                    summary += f" {warning}"
                    if not is_on_demand(schedule.cron_expr):
                        summary += " Pausing it instead keeps it stopped across restarts."
                if prepare:
                    if (
                        confirmed_name is not None
                        and confirmed_name not in (schedule.name, _routine_name(schedule))
                        and not (by_name and confirmed_name == given)
                    ):
                        try:
                            named, _, used_name, _ = await self._find(caller, confirmed_name, action)
                            matches_name = used_name and named.id == schedule.id
                        except (LookupError, ValueError):
                            matches_name = False
                        if not matches_name:
                            return f"Not done: schedule {schedule.id} is named '{_routine_name(schedule)}'. Call again with that name."
                    return {"schedule_id": schedule.id, "name": _routine_name(schedule), "details": summary}
                if details != summary or confirmed_name != _routine_name(schedule):
                    return "Not done: the schedule details need a fresh confirmation. Call delete_schedule again."
            handler = getattr(
                caller.agent_os, f"_routine_api_{route.route}" if route.routine else f"_schedule_api_{route.route}"
            )
            request = _person_request(caller.app, caller.authority, caller.user_id, *route.method_path)
            saved = replace(caller.authority, enforce_tools=False) if caller.authority is not None else None
            with authorization_scope(lambda: saved):
                result = await handler(schedule.id, request)
        except HTTPException as exc:
            return f"Not done: {exc.detail}"
        except (LookupError, PermissionError, ValueError) as exc:
            return f"Not done: {exc}"
        if action == "delete":
            return f"Deleted {what} and its run history." + (f" {warning}" if warning else "")
        if action == "pause":
            if kind == "automation":
                return (
                    f"Paused {what}, until it is resumed. Tell the person what this stops: {AUTOMATION_PAUSED_EFFECT}"
                )
            return f"Paused {what}. It does not run until it is resumed with resume_schedule."
        next_run = _epoch_to_iso((result or {}).get("next_run_at")) if isinstance(result, dict) else None
        return f"Resumed {what}." + (f" Its next run is at {next_run}." if next_run else "")

    async def _run(self, given: str, run_context: Any) -> str:
        from fastapi import HTTPException

        from agno.company.execution import _call
        from agno.company.routines import _person_request
        from agno.run.authorization import authorization_scope

        schedule: Optional[Schedule] = None
        what, archived = "", False
        try:
            caller = await self._person(run_context, "run a Routine")
            handler = caller.agent_os._routine_api_trigger
            if handler is None:
                return "Not done: Company is not running here, so there is no Routine to run."
            schedule, route, _, denied = await self._find(caller, given, "trigger")
            goals = await self._goal_names(caller.agent_os, [schedule])
            what = f"{self._label(schedule, goals, caller.user_id)} ({schedule.id})"
            if _kind(schedule) == "company":
                return f"Not done: {what} names no Goal, so it cannot run."
            if denied:
                return (
                    f"Not done: to run {what} you need the following permissions: {', '.join(denied)}. "
                    "Ask an administrator for access."
                )
            if _archived(schedule):
                return f"Not done: {what} is archived, so it was not run. It runs again once it is restored."
            goal = goals.get(str(_goal_id(schedule))) or {}
            archived = goal.get("deleted_at") is not None
            db = caller.agent_os.db
            known = {row["id"] for row in (await _call(db, "get_schedule_runs", schedule.id, limit=20))[0]}
            request = _person_request(caller.app, caller.authority, caller.user_id, *route.method_path)
            poller = getattr(caller.app.state, "scheduler_poller", None)
            if poller is None:
                # The scheduler holds the run and stops it at shutdown.
                return "Not done: Scheduler is not running"
            saved = replace(caller.authority, enforce_tools=False) if caller.authority is not None else None
            with authorization_scope(lambda: saved):
                # The route answers when the run ends, so the run goes on after this tool has answered.
                run = asyncio.create_task(handler(schedule.id, request), name=f"Routine run of {schedule.id}")
            poller.track(run)
            record: Optional[Dict[str, Any]] = None
            deadline = time.monotonic() + RUN_START_WAIT_SECONDS
            try:
                while not run.done() and time.monotonic() < deadline and not (record or {}).get("run_id"):
                    await asyncio.wait({run}, timeout=0.25)
                    rows = (await _call(db, "get_schedule_runs", schedule.id, limit=20))[0]
                    record = next((row for row in rows if row["id"] not in known), None)
            finally:
                if not run.done():
                    # Nobody waits for the run from here on, so its failure is logged.
                    run.add_done_callback(_log_failure)
            ended = run.done()
            if ended:
                record = run.result()
        except HTTPException as exc:
            if exc.status_code == 409 and schedule is not None and not schedule.enabled:
                return (
                    f"Not done: {what} is paused, so it was not run. {_paused_by(schedule)} "
                    "Tell the person. Resume it only if they ask."
                )
            if exc.status_code == 404 and archived:
                return f"Not done: {what} was not run. A Routine does not run while its Goal is archived."
            return f"Not done: {exc.detail}"
        except (LookupError, PermissionError, ValueError) as exc:
            return f"Not done: {exc}"
        where = f"listed as Tasks under Goal '{goal.get('name')}' (goal_id {_goal_id(schedule)})"
        if record is None:
            return (
                f"{what} was asked to run, and AgentOS has not recorded the run yet. Tell the person it may not "
                "have started."
            )
        run_id = f", run {record['run_id']}" if record.get("run_id") else ""
        if not ended:
            return (
                f"Started {what}{run_id}. The run has not ended, and this tool does not wait for it. Nothing it "
                "proposes is known yet: a Task listed now is from before this run. Tell the person it has started, "
                f"and that what it proposes will be {where} when the run ends."
            )
        status = record.get("status")
        if status == "success":
            return (
                f"Ran {what}{run_id}, and the run has ended. What it proposed is {where}: read them with "
                "list_company_tasks."
            )
        if status == "paused":
            return f"Started {what}{run_id}. The run paused and waits for a person's approval in AgentOS."
        error = f": {record['error']}" if record.get("error") else ""
        return f"The run of {what}{run_id} ended as {status}{error}."

    def run_routine(self, routine: str, _agno_run_context: Optional[Any] = None) -> str:
        """Run a Company Routine now.

        Args:
            routine: The Routine's ID, or its name.
        """
        return "Running a Routine needs an asynchronous run. Run it from AgentOS instead."

    async def arun_routine(self, routine: str, _agno_run_context: Optional[Any] = None) -> str:
        """Run a Company Routine now, when a person asks to run or trigger it. A paused Routine is
        not run. This returns when the run has started and does not wait for it to end, so what the
        Routine proposes is not known yet: say it has started and where its proposals will appear.

        Args:
            routine: The Routine's ID, or its name as the person said it.
        """
        return await self._run(routine, _agno_run_context)

    def pause_schedule(self, schedule: str, _agno_run_context: Optional[Any] = None) -> str:
        """Pause a schedule so it stops running.

        Args:
            schedule: The schedule's ID, or its name.
        """
        from agno.agents.base import run_coroutine_sync

        return run_coroutine_sync(self.apause_schedule(schedule, _agno_run_context))

    async def apause_schedule(self, schedule: str, _agno_run_context: Optional[Any] = None) -> str:
        """Pause a schedule so it stops running, until it is resumed. Works for a person's schedule,
        a Company Routine, a Company schedule left with no Goal, and Company automation. Use it when
        a person asks to stop, kill, disable, pause or switch off a schedule or a Routine. When the
        person may not, the answer says why and who can.

        Args:
            schedule: The schedule's ID, or its name. Company automation's ID is agno-company-automation.
        """
        return await self._change("pause", schedule, _agno_run_context)

    def resume_schedule(self, schedule: str, _agno_run_context: Optional[Any] = None) -> str:
        """Resume a paused schedule.

        Args:
            schedule: The schedule's ID, or its name.
        """
        from agno.agents.base import run_coroutine_sync

        return run_coroutine_sync(self.aresume_schedule(schedule, _agno_run_context))

    async def aresume_schedule(self, schedule: str, _agno_run_context: Optional[Any] = None) -> str:
        """Resume a paused schedule, so it runs again on its cron. A Routine resumes only while its
        Goal is active and its executor exists.

        Args:
            schedule: The schedule's ID, or its name. Company automation's ID is agno-company-automation.
        """
        return await self._change("resume", schedule, _agno_run_context)

    def delete_schedule(
        self,
        schedule_id: str,
        name: _OptionalString = None,
        _agno_run_context: Optional[Any] = None,
        details: _OptionalString = None,
    ) -> str:
        """Delete a schedule and its run history.

        Args:
            schedule_id: The schedule's ID or the name the person gave. Use the name directly when no ID was given.
            name: The schedule's name when known.
            details: Leave empty. AgentOS fills this in for the person confirming the deletion.
        """
        from agno.agents.base import run_coroutine_sync

        return run_coroutine_sync(self.adelete_schedule(schedule_id, name, _agno_run_context, details))

    async def adelete_schedule(
        self,
        schedule_id: str,
        name: _OptionalString = None,
        _agno_run_context: Optional[Any] = None,
        details: _OptionalString = None,
    ) -> str:
        """Delete a schedule and its run history after the person confirms. A Routine declared in
        code returns at startup. Use this when the person asks to delete or remove a schedule.
        To stop it running, pause it. Company automation cannot be deleted.

        Args:
            schedule_id: The schedule's ID or the name the person gave. Use the name directly when no ID was given.
            name: The schedule name the person is confirming. Null when the person
                gave only the ID and the name is not known: never put the ID here.
            details: Leave empty. AgentOS fills this in for the person confirming the deletion.
        """
        return await self._change("delete", schedule_id, _agno_run_context, confirmed_name=name, details=details)
