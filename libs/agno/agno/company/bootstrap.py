"""Rehydrate code declarations by stable identity without resetting human edits."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Optional
from uuid import NAMESPACE_URL, uuid5

from agno.company.declarations import Goal, Source
from agno.company.execution import _call
from agno.company.routines import _approve_source_destinations, _declared_schedule_fields, _require_migrated_routine
from agno.db.schemas.goals import declaration_value
from agno.db.schemas.scheduler import Schedule
from agno.db.utils import is_unique_violation
from agno.scheduler import ScheduleManager


async def _create_declared_routine(schedule_db: Any, fields: Any, owner: Optional[str], enabled: bool) -> Any:
    """Insert a Routine that declares auto_accept, or return the Routine already stored under its name.

    The insert carries the declared marker, so a Routine never exists with a policy and no grant. A
    Routine that already exists is returned as it is: its grant belongs to whoever wrote it.
    """
    import time
    from uuid import uuid4

    from agno.company.manager import _routine_provenance
    from agno.company.routines import _DECLARED
    from agno.db.schemas.scheduler import Schedule
    from agno.scheduler.cron import next_run_for

    found = await _call(schedule_db, "get_schedule_by_name", fields["name"], user_id=owner)
    if found is not None:
        return Schedule.from_dict(found)
    # No person wrote this policy. The marker says it runs as the deployment.
    row = Schedule(
        id=str(uuid4()),
        user_id=owner,
        name=fields["name"],
        endpoint=fields["endpoint"],
        payload={**fields["payload"], "_agno_company_acceptance": dict(_DECLARED)},
        cron=fields["cron"],
        timezone=fields["timezone"],
        enabled=enabled,
        next_run_at=next_run_for(fields["cron"], fields["timezone"]),
        created_at=int(time.time()),
        **_routine_provenance(fields["endpoint"]),
    )
    return Schedule.from_dict(await _call(schedule_db, "create_schedule", row.to_dict()))


def _declared_goal_id(goal: Goal) -> str:
    if goal.sync_on_deploy and not (goal.id and goal.id.strip()):
        raise ValueError("Goal sync_on_deploy requires a stable id. For an existing Goal, use its saved id.")
    return goal.id or str(uuid5(NAMESPACE_URL, "agno:company:product:" + goal.name))


def _declared_source_id(goal_id: str, source: Source) -> str:
    return source.id or str(uuid5(NAMESPACE_URL, goal_id + ":" + source.type + ":" + source.reference))


@dataclass
class _GoalFields:
    seed: dict[str, Optional[str]] = field(default_factory=dict)
    synced: set[str] = field(default_factory=set)
    sources: dict[str, dict] = field(default_factory=dict)
    routines: dict[str, dict] = field(default_factory=dict)


@dataclass
class _RoutineSync:
    matched: dict[str, dict] = field(default_factory=dict)
    initial_names: list[str] = field(default_factory=list)


def _deployment_goal_fields(goals: list[Goal]) -> dict[str, _GoalFields]:
    """Combine the initial seed and the fields owned by opted-in declarations before writing any Goal."""
    by_id = {_declared_goal_id(goal): _GoalFields() for goal in goals if goal.sync_on_deploy}
    for goal in sorted(goals, key=lambda item: not item.sync_on_deploy):
        goal_id = _declared_goal_id(goal)
        fields = by_id.get(goal_id)
        if fields is None:
            continue
        for source in goal.sources:
            key = _declared_source_id(goal_id, source)
            if goal.sync_on_deploy or key in fields.sources:
                data = source.model_dump()
                if fields.sources.setdefault(key, data) != data:
                    raise ValueError(f"Conflicting declarations for Goal {goal_id!r} Source {key!r}")
        for routine in goal.routines:
            if goal.sync_on_deploy or routine.name in fields.routines:
                data = routine.model_dump()
                if fields.routines.setdefault(routine.name, data) != data:
                    raise ValueError(f"Conflicting declarations for Goal {goal_id!r} Routine {routine.name!r}")
        for key in goal.model_fields_set & {"name", "objective"}:
            value = getattr(goal, key)
            if key in fields.seed and fields.seed[key] != value:
                # Equivalent YAML and Python strings get the same seed in either declaration order.
                value = declaration_value(key, value)
                if declaration_value(key, fields.seed[key]) != value:
                    raise ValueError(f"Conflicting declarations for Goal {goal_id!r} field {key!r}")
            fields.seed[key] = value
            if goal.sync_on_deploy:
                fields.synced.add(key)
    return by_id


async def _declared_slack_source(db: Any, goal_id: str, reference: str) -> bool:
    """Whether the Goal already has an active Slack Source for the channel a declaration names."""
    from agno.company.slack_source import declares_slack_source

    page = 1
    while True:
        rows, total = await _call(db, "get_sources", goal_id=goal_id, limit=100, page=page)
        if any(declares_slack_source(row, reference) for row in rows):
            return True
        if not rows or page * 100 >= total:
            return False
        page += 1


async def _deployment_routines(schedule_db: Any) -> dict[str, dict[str, list[str]]]:
    """Index the stored declaration markers, including Routines unlinked by archive."""
    from agno.company.routine_binding import stored_binding

    by_goal: dict[str, dict[str, list[str]]] = {}
    if not await _call(schedule_db, "table_exists", schedule_db.schedules_table_name):
        return by_goal
    for schedule in await ScheduleManager(schedule_db).alist_all():
        if schedule.managed_by == "company" and "declared_account" in stored_binding(schedule):
            goal_id = ((schedule.payload or {}).get("metadata") or {}).get("goal_id")
            if goal_id:
                by_goal.setdefault(goal_id, {}).setdefault(schedule.name, []).append(schedule.id)
    return by_goal


def _matches_previous_owner(row: dict[str, Any], goal_id: str) -> bool:
    metadata = (row.get("payload") or {}).get("metadata") or {}
    if row.get("managed_by") != "company" or metadata.get("goal_id") != goal_id:
        return False
    # An edit can give a declared Routine a personal grant. Only its creation can establish its origin.
    # On 3.3.0 the API also recorded initial_enabled for Routines created disabled.
    caller_created = metadata.get("routine_origin") == "caller" or "initial_enabled" in metadata
    return metadata.get("deleted_at") is None or not caller_created


async def arehydrate_goal(
    db: Any,
    goal: Goal,
    registry: Any = None,
    schedule_db: Any = None,
    scoped_user_id: Optional[str] = None,
    *,
    agent_os: Any = None,
    trusted: bool = False,
    _marked: Optional[dict[str, list[str]]] = None,
    _pending_sync: Optional[dict[str, _GoalFields]] = None,
    _routine_sync: Optional[_RoutineSync] = None,
    _adopt: bool = False,
):
    """Insert declared records once, repair interrupted linking, and retain later edits.

    Only trusted deployment declarations may sync Goal fields or carry auto_accept. The
    policy is saved when a Routine is first created; an existing Routine keeps its stored setting.
    """
    import time

    from agno.company.routines import _require_routine_goal
    from agno.utils.log import log_warning

    goal_id = _declared_goal_id(goal)
    routine_fields = []
    for routine in goal.routines:
        try:
            routine_fields.append(
                _declared_schedule_fields(goal_id, routine, registry, agent_os=agent_os, trusted=trusted)
            )
        except ValueError as exc:
            raise ValueError(
                f"Goal {goal.name!r}, Routine {routine.name!r}, "
                f"executor {routine.executor_type} {routine.executor_id!r}: {exc}"
            ) from exc
    _require_routine_goal(goal_id)
    seed = {
        "name": goal.name,
        "objective": goal.objective,
        "id": goal_id,
        "metadata": goal.metadata,
        "user_id": goal.user_id,
        "created_at": int(time.time()),
        "updated_at": None,
        "deleted_at": None,
    }
    goal_fields = None
    if trusted:
        # Only the first part reconciles this Goal and its managed Sources. Routine matching
        # still uses the owner and service-account declaration from each individual part.
        pending = _pending_sync if _pending_sync is not None else _deployment_goal_fields([goal])
        goal_fields = pending.pop(goal_id, None)
    routine_sync = _routine_sync if _routine_sync is not None else _RoutineSync()
    if goal_fields is not None:
        row, conflicts, routine_sync.initial_names = await _call(
            db,
            "sync_goal_declaration",
            {**seed, **goal_fields.seed},
            goal_fields.synced,
            None if _adopt else goal_fields.sources,
            routine_names=list(goal_fields.routines),
            adopt=_adopt,
        )
        for field in conflicts:
            log_warning(f"Goal {goal_id!r} has a deployment conflict on {field!r}. Keeping the saved value.")
    else:
        row = await _call(db, "get_goal", goal_id, include_deleted=True)
        if row is None:
            try:
                row = await _call(db, "create_goal", seed)
            except Exception as exc:
                if not is_unique_violation(exc):
                    raise
                row = await _call(db, "get_goal", goal_id, include_deleted=True)
        if row is None:
            raise RuntimeError("Goal rehydration failed")
    archived = row.get("deleted_at") is not None
    reconcile_accounts = trusted and getattr(agent_os, "authorization", False)
    if archived and not reconcile_accounts:
        return row
    # An existing owner remains authoritative; declarations never reassign ownership.
    for source in goal.sources if not archived and not (trusted and goal.sync_on_deploy) else ():
        source_id = _declared_source_id(goal_id, source)
        existing_source = await _call(db, "get_source", source_id, include_deleted=True)
        if existing_source is not None and existing_source["goal_id"] != goal_id:
            raise ValueError("Source id belongs to another Goal")
        if existing_source is None and source.type == "slack" and source.id is None:
            # A channel a person already added to the Goal in chat is the declared Source, under the ID it has.
            if await _declared_slack_source(db, goal_id, source.reference):
                continue
        if existing_source is None:
            try:
                await _call(
                    db,
                    "create_source",
                    {
                        **source.model_dump(exclude={"id"}),
                        "id": source_id,
                        "goal_id": goal_id,
                        "user_id": row["user_id"],
                        "created_at": int(time.time()),
                        "updated_at": None,
                        "deleted_at": None,
                    },
                )
            except Exception as exc:
                if not is_unique_violation(exc):
                    raise
                existing_source = await _call(db, "get_source", source_id, include_deleted=True)
                if existing_source is None or existing_source["goal_id"] != goal_id:
                    raise ValueError("Source id belongs to another Goal") from exc
    schedule_db = schedule_db if schedule_db is not None else db
    schedules = ScheduleManager(schedule_db)
    from agno.company.manager import _routine_provenance
    from agno.company.routine_binding import reconcile_binding

    routine_owner = goal.user_id if goal.user_id is not None else row["user_id"]
    linked: dict[str, list[dict[str, Any]]] = {}
    for schedule_id in (row.get("metadata") or {}).get("routine_ids") or []:
        found = await _call(schedule_db, "get_schedule", schedule_id)
        if found is not None:
            linked.setdefault(found["name"], []).append(found)
    marked = _marked
    if marked is None:
        marked = (await _deployment_routines(schedule_db)).get(goal_id, {}) if trusted else {}
    for routine, fields in zip(goal.routines, routine_fields):
        fields["cron"] = fields.pop("cron_expr")
        name = fields["name"]
        candidates = linked.get(name, [])
        if trusted:
            # A marked Routine keeps its declaration across archive, independent of its owner.
            matches = []
            for schedule_id in marked.get(name, []):
                current = await _call(schedule_db, "get_schedule", schedule_id)
                if current is not None and current["name"] == name:
                    matches.append(current)
            if not matches:
                exact = await _call(schedule_db, "get_schedule_by_name", name, user_id=row["user_id"])
                if (
                    exact is not None
                    and exact.get("user_id") != routine_owner
                    and not _matches_previous_owner(exact, goal_id)
                ):
                    exact = None
                matches = [exact] if exact is not None else candidates
            if len(matches) > 1:
                log_warning(
                    f"Multiple Routines match {name!r} on Goal {goal_id!r}. Resolve their names to apply the deployment declaration."
                )
                continue
            existing = matches[0] if matches else None
        else:
            existing = (
                candidates[-1]
                if candidates
                else await _call(schedule_db, "get_schedule_by_name", name, user_id=row["user_id"])
            )
        # Restore keeps the stored Routine, so rotate its account even while the Goal is archived.
        # Archived Goals never seed new Routines or claim a name belonging to another Goal.
        if archived and (
            existing is None
            or existing.get("managed_by") != "company"
            or ((existing.get("payload") or {}).get("metadata") or {}).get("goal_id") != goal_id
        ):
            continue
        if _adopt and existing is None:
            continue
        if existing is not None:
            schedule = Schedule.from_dict(existing)
        else:
            try:
                if routine.auto_accept:
                    # The schedule manager drops an acceptance grant from every payload it writes.
                    await _approve_source_destinations(db, fields["payload"]["metadata"])
                    schedule = await _create_declared_routine(schedule_db, fields, routine_owner, routine.enabled)
                else:
                    schedule = await schedules.acreate(
                        **fields,
                        user_id=routine_owner,
                        if_exists="skip",
                        enabled_on_create=routine.enabled,
                        provenance=_routine_provenance(fields["endpoint"]),
                    )
            except Exception as exc:
                if not is_unique_violation(exc):
                    raise
                existing = await _call(schedule_db, "get_schedule_by_name", fields["name"], user_id=routine_owner)
                if existing is None:
                    raise
                schedule = Schedule.from_dict(existing)
        if schedule.managed_by == "company":
            _require_migrated_routine(schedule.id, schedule.payload, schedule_db.schedules_table_name)
        if schedule.managed_by != "company" or (schedule.payload or {}).get("metadata", {}).get("goal_id") != goal_id:
            raise ValueError("Routine name is already used by another schedule")
        # An archived Routine stays out of the Goal's routine_ids until it is restored.
        if (
            not archived
            and schedule.id not in ((row.get("metadata") or {}).get("routine_ids") or [])
            and (schedule.payload or {}).get("metadata", {}).get("deleted_at") is None
        ):
            row = await _call(db, "add_goal_routine", goal_id, schedule.id)
        if trusted and goal.sync_on_deploy and not archived:
            explicit = routine.model_fields_set & {"cron", "timezone", "instructions", "template"}
            if routine.template is not None:
                explicit.add("instructions")
            if "executor_id" in routine.model_fields_set:
                explicit.add("executor")
            # Split declarations can agree on a default while only one explicitly supplies it.
            explicit.update(routine_sync.matched.get(schedule.id, {}).get("explicit", ()))
            routine_sync.matched[schedule.id] = {
                **fields,
                "cron_expr": fields["cron"],
                "account": routine.service_account,
                "explicit": explicit,
                "first_opt_in": routine.name in routine_sync.initial_names,
                "adopt": _adopt,
            }
        if reconcile_accounts and not _adopt:
            await reconcile_binding(schedule_db, schedule, routine.service_account, routine_owner, fields)
    if trusted and goal.sync_on_deploy and not archived and _routine_sync is None:
        await _sync_routines(schedule_db, goal_id, routine_sync.matched)
    if reconcile_accounts and _marked is None:
        await _retire_omitted_routines(schedule_db, marked, {fields["name"] for fields in routine_fields})
    return row


async def _sync_routines(db: Any, goal_id: str, matched: dict) -> None:
    from agno.utils.log import log_warning

    for conflict in await _call(db, "sync_routine_declarations", goal_id, matched):
        log_warning(f"Goal {goal_id!r} has a deployment conflict on {conflict!r}. Keeping the saved value.")


async def _retire_omitted_routines(db: Any, marked: dict[str, list[str]], declared: set[str]) -> None:
    from agno.company.routine_binding import reconcile_binding

    for name in marked.keys() - declared:
        for schedule_id in marked[name]:
            current = await _call(db, "get_schedule", schedule_id)
            if current is not None and current["name"] == name:
                await reconcile_binding(db, Schedule.from_dict(current), account=None, owner=None, fields=None)


def rehydrate_goal(
    db: Any,
    goal: Goal,
    registry: Any = None,
    schedule_db: Any = None,
    scoped_user_id: Optional[str] = None,
    *,
    agent_os: Any = None,
    trusted: bool = False,
):
    """Synchronous startup counterpart; use arehydrate_goal inside an event loop."""
    return asyncio.run(
        arehydrate_goal(
            db,
            goal,
            registry,
            schedule_db=schedule_db,
            scoped_user_id=scoped_user_id,
            agent_os=agent_os,
            trusted=trusted,
        )
    )


async def arehydrate_product(db: Any, product: Goal, *args: Any, **kwargs: Any):
    """The agno 3.2 name of arehydrate_goal."""
    return await arehydrate_goal(db, product, *args, **kwargs)


def rehydrate_product(db: Any, product: Goal, *args: Any, **kwargs: Any):
    """The agno 3.2 name of rehydrate_goal."""
    return rehydrate_goal(db, product, *args, **kwargs)


async def _seed_default_project(db: Any) -> None:
    """Store the Default Project at startup. Two processes starting at once store one.

    Other than a pending migration, a failure is logged and Company starts: the Project is stored
    again on its first use.
    """
    from agno.company.manager import AsyncCompanyManager, CompanyManager
    from agno.db.base import AsyncBaseDb
    from agno.exceptions import MigrationRequiredError
    from agno.utils.log import log_warning

    manager = AsyncCompanyManager(db) if isinstance(db, AsyncBaseDb) else CompanyManager(db)
    try:
        await _call(manager, "default_project")
    except NotImplementedError:
        return
    except MigrationRequiredError:
        raise
    except Exception as exc:
        log_warning(f"The Default Project was not stored at startup and is stored on its first use: {exc}")


async def _start_company(agent_os: Any, *, adopt_goal_id: Optional[str] = None) -> bool:
    """Apply CompanyConfig and the Goals declared in code. False when a database must be migrated first.

    AgentOS starts either way. Until the migration, Company refuses at first use with the same error.
    The migrate endpoint calls this again, so Company starts without a restart.
    """
    from agno.company.details import _seed_company
    from agno.exceptions import MigrationRequiredError
    from agno.utils.log import log_debug, log_error

    try:
        goals = [Goal.model_validate(declaration) for declaration in agent_os.company.goals]
        if adopt_goal_id is not None:
            goals = [goal for goal in goals if goal.sync_on_deploy and goal.id == adopt_goal_id]
            if not goals:
                raise ValueError(f"No deployment Goal {adopt_goal_id!r} with sync_on_deploy=True")
        pending_sync = _deployment_goal_fields(goals)
        if adopt_goal_id is None and agent_os._company_db is not None:
            await _seed_company(agent_os)
            await _seed_default_project(agent_os._company_db)
        schedule_db = agent_os.db if agent_os.db is not None else agent_os._company_db
        marked = await _deployment_routines(schedule_db) if agent_os.company.goals else {}
        matched = {key: _RoutineSync() for key in pending_sync}
        declared: dict[str, set[str]] = {}
        for goal in goals:
            goal_id = _declared_goal_id(goal)
            declared.setdefault(goal_id, set()).update(f"{goal_id}.{routine.name}" for routine in goal.routines)
            for routine in goal.routines:
                if routine.service_account and agent_os.authorization:
                    registered = getattr(agent_os._authz_role_store, "service_accounts", {})
                    if routine.service_account not in registered:
                        raise ValueError(
                            f"Goal {goal.name!r}, Routine {routine.name!r}: unknown service account {routine.service_account!r}"
                        )
            row = await arehydrate_goal(
                agent_os._company_db,
                goal,
                agent_os.registry,
                schedule_db=agent_os.db,
                agent_os=agent_os,
                trusted=True,
                _marked=marked.get(goal_id, {}),
                _pending_sync=pending_sync,
                _routine_sync=matched.get(goal_id),
                _adopt=adopt_goal_id is not None,
            )
            if row.get("deleted_at") is not None:
                matched.pop(goal_id, None)
        for goal_id, routines in matched.items():
            await _sync_routines(schedule_db, goal_id, routines.matched)
        if agent_os.authorization and adopt_goal_id is None:
            for goal_id, names in declared.items():
                await _retire_omitted_routines(schedule_db, marked.get(goal_id, {}), names)
    except MigrationRequiredError as exc:
        if adopt_goal_id is not None:
            raise
        # Reported once, not again each time the migrate endpoint tries.
        (log_debug if agent_os._company_start_pending else log_error)(f"Company is not started: {exc}")
        agent_os._company_start_pending = True
        return False
    if adopt_goal_id is None:
        agent_os._company_start_pending = False
    return True


async def aadopt_goal_declaration(agent_os: Any, goal_id: str) -> None:
    """Apply one opted-in Goal's explicit Goal and Routine fields once from trusted deployment code."""
    if not goal_id or not goal_id.strip():
        raise ValueError("A stable Goal ID is required for adoption")
    await _start_company(agent_os, adopt_goal_id=goal_id)


def adopt_goal_declaration(agent_os: Any, goal_id: str) -> None:
    """Synchronous counterpart for an operator running a one-time adoption in the deployment shell."""
    asyncio.run(aadopt_goal_declaration(agent_os, goal_id))


@asynccontextmanager
async def _company_lifespan(app: Any, agent_os: Any):
    await _start_company(agent_os)
    # Super Agent tools start Task runs through this app's executor route, as the HTTP API does.
    agent_os._company_app = app
    try:
        yield
    finally:
        agent_os._company_app = None
