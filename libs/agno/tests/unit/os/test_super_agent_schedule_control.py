"""Super Agent pauses, resumes and deletes schedules in chat by the API's rules, and says why when it cannot."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.company.routines import _ensure_automation_schedule
from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID, Schedule
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, CompanyConfig
from agno.os.authz import Authorization
from agno.os.manager.schedule_control import AUTOMATION_PAUSED_EFFECT, ScheduleControlTools
from agno.tools.scheduler import SchedulerTools
from tests.unit.os.test_company_decision_tools import SECRET, automated_callers, context, headers

ADMIN = ["agent_os:admin"]
MEMBER = ["schedules:read", "schedules:write", "schedules:delete", "agents:run", "routines:read", "goals:read"]
ROUTINE_WRITER = [*MEMBER, "routines:write"]


class System:
    def __init__(self, tmp_path, isolation=False, authorization=True, stored_admin=None, roles=None):
        self.db = SqliteDb(db_file=str(tmp_path / "schedule-control.db"))
        options = {"user_isolation": isolation}
        if authorization:
            options["authorization"] = Authorization(verification_keys=[SECRET], algorithm="HS256")
        for name, permissions in (roles or {}).items():
            options["authorization"].define_role(name, permissions)
        if stored_admin:
            # An administrator by a stored role: the role store holds the admin scope, and no token carries it.
            options["authorization"].define_role("owner", ["agent_os:admin"])
            options["authorization"].assign(stored_admin, "owner")
        self.os = AgentOS(
            id="company-decision-tools",
            db=self.db,
            agents=[Agent(id="reader", db=self.db, telemetry=False)],
            company=CompanyConfig(),
            telemetry=False,
            **options,
        )
        app = self.os.get_app()
        self.os._company_app = self.os._manager_app = app
        self.client = TestClient(app)
        asyncio.run(_ensure_automation_schedule(self.db))

    def call(self, tool, run_context, **arguments):
        tools = ScheduleControlTools(self.os)
        if tool == "delete_schedule":
            prepared = asyncio.run(tools._prepare_delete(arguments, run_context))
            if isinstance(prepared, str):
                return prepared
            arguments = prepared
        method = getattr(tools, "a" + tool)
        return asyncio.run(method(**arguments, _agno_run_context=run_context))

    def routine(self, name="review", cron="0 9 * * *", goal="Docs"):
        admin = headers(ADMIN, user="ada")
        goal_id = self.client.post("/company/goals", json={"name": goal}, headers=admin).json()["id"]
        body = dict(goal_id=goal_id, name=name, executor_type="agent", executor_id="reader", instructions="Review")
        created = self.client.post("/company/routines", json={**body, "cron_expr": cron}, headers=admin)
        assert created.status_code == 201, created.text
        return goal_id, created.json()["id"]

    def persons_schedule(self, user="sam", name="nightly", metadata=None):
        body = dict(name=name, cron_expr="0 2 * * *", endpoint="/agents/reader/runs", payload={"message": "Run"})
        if metadata is not None:
            body["payload"]["metadata"] = metadata
        created = self.client.post("/schedules", json=body, headers=headers(MEMBER, user=user))
        assert created.status_code == 201, created.text
        return created.json()["id"]

    def orphan(self):
        row = Schedule(
            id="orphan",
            name="this-agentos.agentos-maintenance",
            cron_expr="0 9 * * *",
            endpoint="/agents/company-manager-internal/runs",
            managed_by="company",
            payload={"message": "Maintain"},
            next_run_at=1,
        )
        self.db.create_schedule(row.to_dict())
        return "orphan"

    def unowned(self, name="nightly"):
        # A schedule the application created in code: a person's kind of schedule, with no owner.
        row = Schedule(
            id="unowned-" + name,
            name=name,
            cron_expr="0 2 * * *",
            endpoint="/agents/reader/runs",
            payload={"message": "Run"},
            next_run_at=1,
        )
        self.db.create_schedule(row.to_dict())
        return row.id

    def enabled(self, schedule_id):
        row = self.db.get_schedule(schedule_id)
        return None if row is None else row["enabled"]


@pytest.fixture
def system(tmp_path):
    built = System(tmp_path)
    yield built
    built.db.close()


@pytest.fixture
def isolated(tmp_path):
    built = System(tmp_path, isolation=True)
    yield built
    built.db.close()


admin = lambda: context(ADMIN, user="ada")  # noqa: E731
member = lambda user="sam": context(MEMBER, user=user)  # noqa: E731


def test_an_administrator_pauses_resumes_and_deletes_a_routine_by_name(system):
    goal_id, routine_id = system.routine()

    paused = system.call("pause_schedule", admin(), schedule="review")
    assert paused.startswith("Paused Routine 'review' of Goal 'Docs'") and routine_id in paused, paused
    assert system.enabled(routine_id) is False
    resumed = system.call("resume_schedule", admin(), schedule=routine_id)
    assert resumed.startswith("Resumed Routine 'review' of Goal 'Docs'") and "next run" in resumed, resumed
    assert system.enabled(routine_id) is True

    wrong = system.call("delete_schedule", admin(), schedule_id=routine_id, name="nightly")
    assert wrong.startswith("Not done") and "is named 'review'" in wrong and system.enabled(routine_id) is True
    deleted = system.call("delete_schedule", admin(), schedule_id=routine_id, name="review")
    assert deleted.startswith("Deleted Routine 'review' of Goal 'Docs'"), deleted
    # A person who gave only the ID confirms the ID: no name is checked.
    _, second = system.routine(name="weekly", goal="Site")
    assert system.call("delete_schedule", admin(), schedule_id=second, name=None).startswith("Deleted Routine 'weekly'")
    assert system.db.get_schedule(routine_id) is None
    assert routine_id not in (system.db.get_goal(goal_id)["metadata"].get("routine_ids") or [])


def test_a_routine_is_paused_by_a_person_with_the_routine_permissions_and_deleted_only_by_an_administrator(system):
    _, routine_id = system.routine()

    refused = system.call("pause_schedule", member(), schedule=routine_id)
    assert refused.startswith("Not done") and "routines:write" in refused and "administrator" in refused, refused
    assert system.enabled(routine_id) is True

    writer = context(ROUTINE_WRITER, user="sam")
    assert system.call("pause_schedule", writer, schedule=routine_id).startswith("Paused")
    assert system.enabled(routine_id) is False
    refused = system.call("delete_schedule", writer, schedule_id=routine_id, name="review")
    assert refused.startswith("Not done") and "Only an administrator can delete it" in refused, refused
    assert "You can pause it with pause_schedule" in refused
    assert system.db.get_schedule(routine_id) is not None


def test_a_routine_of_an_archived_goal_is_paused_and_deleted_and_not_resumed(system):
    goal_id, routine_id = system.routine()
    assert system.client.delete("/company/goals/" + goal_id, headers=headers(ADMIN, user="ada")).status_code == 204

    paused = system.call("pause_schedule", admin(), schedule=routine_id)
    assert paused.startswith("Paused Routine 'review' of Goal 'Docs', which is archived"), paused
    refused = system.call("resume_schedule", admin(), schedule=routine_id)
    assert refused.startswith("Not done") and system.enabled(routine_id) is False, refused
    assert system.call("delete_schedule", admin(), schedule_id=routine_id, name="review").startswith("Deleted")


def test_company_automation_is_paused_and_resumed_by_an_administrator_only(system):
    refused = system.call("pause_schedule", member(), schedule="Company automation")
    assert refused.startswith("Not done") and "Only an administrator can pause it" in refused, refused
    assert system.enabled(COMPANY_AUTOMATION_SCHEDULE_ID) is True

    paused = system.call("pause_schedule", admin(), schedule=COMPANY_AUTOMATION_SCHEDULE_ID)
    assert paused.startswith("Paused Company automation") and AUTOMATION_PAUSED_EFFECT in paused, paused
    assert system.enabled(COMPANY_AUTOMATION_SCHEDULE_ID) is False
    refused = system.call(
        "delete_schedule", admin(), schedule_id=COMPANY_AUTOMATION_SCHEDULE_ID, name="Company automation"
    )
    assert refused.startswith("Not done: Company automation cannot be deleted"), refused
    assert system.call("resume_schedule", admin(), schedule="company automation").startswith("Resumed")
    assert system.enabled(COMPANY_AUTOMATION_SCHEDULE_ID) is True


def test_a_company_schedule_with_no_goal_is_stopped_by_an_administrator(system):
    system.orphan()

    refused = system.call("pause_schedule", member(), schedule="orphan")
    assert refused.startswith("Not done") and "Only an administrator can pause it" in refused, refused
    assert system.enabled("orphan") is True
    assert system.call("pause_schedule", admin(), schedule="orphan").startswith("Paused Company schedule")
    assert system.enabled("orphan") is False
    assert "cannot run" in system.call("resume_schedule", admin(), schedule="orphan")
    name = "this-agentos.agentos-maintenance"
    assert system.call("delete_schedule", admin(), schedule_id="orphan", name=name).startswith("Deleted")
    assert system.db.get_schedule("orphan") is None


def test_chat_hides_other_users_schedules_under_isolation(isolated):
    schedule_id = isolated.persons_schedule(user="sam")
    lee = member("lee")
    assert isolated.client.get(f"/schedules/{schedule_id}", headers=headers(MEMBER, user="lee")).status_code == 404
    for tool, key in (
        ("pause_schedule", "schedule"),
        ("resume_schedule", "schedule"),
        ("delete_schedule", "schedule_id"),
    ):
        extra = {"name": "guessed name"} if tool == "delete_schedule" else {}
        hidden = isolated.call(tool, lee, **{key: schedule_id}, **extra)
        missing = isolated.call(tool, lee, **{key: "missing-id"}, **extra)
        assert hidden.replace(schedule_id, "missing-id") == missing
        assert "no schedule has the ID or the name" in hidden
    assert "no schedule has the ID or the name" in isolated.call("pause_schedule", lee, schedule="nightly")
    assert isolated.enabled(schedule_id) is True

    assert isolated.call("pause_schedule", member("sam"), schedule="nightly").startswith("Paused schedule 'nightly'")
    assert isolated.call("resume_schedule", admin(), schedule=schedule_id).startswith("Resumed")
    assert isolated.call("delete_schedule", admin(), schedule_id=schedule_id, name="nightly").startswith("Deleted")


def test_the_listing_says_who_manages_each_schedule_and_what_an_administrator_can_do(system):
    from agno.tools.agentos import AgentOSTools

    _, routine_id = system.routine()
    schedule_id = system.persons_schedule(user="sam")
    system.orphan()

    rows = {row["id"]: row for row in json.loads(AgentOSTools(db=system.db).list_schedules())["schedules"]}

    routine = rows[routine_id]
    assert (routine["managed_by"], routine["routine"], routine["owner"]) == ("company_routine", "review", "ada")
    assert routine["goal_id"] and routine["an_administrator_can"] == ["pause", "resume", "delete"]
    automation = rows[COMPANY_AUTOMATION_SCHEDULE_ID]
    assert (automation["managed_by"], automation["an_administrator_can"]) == ("company_automation", ["pause", "resume"])
    assert (rows["orphan"]["managed_by"], rows["orphan"]["an_administrator_can"]) == ("company", ["pause", "delete"])
    assert (rows[schedule_id]["managed_by"], rows[schedule_id]["owner"]) == ("person", "sam")


def test_two_schedules_with_one_name_are_told_apart(system):
    _, first = system.routine(name="agentos-maintenance", goal="This AgentOS")
    _, second = system.routine(name="agentos-maintenance", goal="Maintenance")

    asked = system.call("pause_schedule", admin(), schedule="agentos-maintenance")

    assert asked.startswith("Not done: 2 schedules are named 'agentos-maintenance'"), asked
    assert first in asked and second in asked and "Goal 'This AgentOS'" in asked and "Goal 'Maintenance'" in asked
    assert system.enabled(first) is True and system.enabled(second) is True


def test_a_name_means_the_persons_own_schedule_and_another_users_is_said_to_be_theirs(system):
    lees = system.persons_schedule(user="lee", name="daily-report")

    # sam owns no schedule of that name. The one found is lee's, and the answer says so.
    paused = system.call("pause_schedule", member("sam"), schedule="daily-report")
    assert paused.startswith(f"Paused user lee's schedule 'daily-report' ({lees})"), paused
    # The confirmation identifies the other owner and binds the delete to their ID.
    args = {"schedule_id": "daily-report", "name": "daily-report"}
    prepared = asyncio.run(ScheduleControlTools(system.os)._prepare_delete(args, member("sam")))
    assert prepared["schedule_id"] == lees and "user lee's schedule" in prepared["details"]
    assert system.db.get_schedule(lees) is not None
    deleted = system.call("delete_schedule", member("sam"), **args)
    assert deleted.startswith("Deleted user lee's schedule 'daily-report'"), deleted

    # With a schedule of their own by that name, the name is their own.
    sams, lees = (
        system.persons_schedule(user="sam", name="nightly"),
        system.persons_schedule(user="lee", name="nightly"),
    )
    assert system.call("pause_schedule", member("sam"), schedule="nightly").startswith("Paused schedule 'nightly' (")
    assert system.enabled(sams) is False and system.enabled(lees) is True
    assert system.call("delete_schedule", member("sam"), schedule_id="nightly", name="nightly").startswith("Deleted")
    assert system.db.get_schedule(sams) is None and system.db.get_schedule(lees) is not None

    # Two other users' schedules with one name are listed with their owners.
    kims = system.persons_schedule(user="kim", name="nightly")
    asked = system.call("pause_schedule", member("sam"), schedule="nightly")
    assert asked.startswith("Not done: 2 schedules are named 'nightly'"), asked
    assert f"{lees} is user lee's schedule 'nightly'" in asked and f"{kims} is user kim's schedule 'nightly'" in asked


def test_a_schedule_with_no_owner_is_not_chosen_over_another_users_of_the_same_name(system):
    sams, unowned = system.persons_schedule(user="sam", name="nightly"), system.unowned("nightly")

    # ada owns neither, so the name does not say which one is meant.
    asked = system.call("delete_schedule", member("ada"), schedule_id="nightly", name="nightly")
    assert asked.startswith("Not done: 2 schedules are named 'nightly'"), asked
    assert f"{sams} is user sam's schedule 'nightly'" in asked and f"{unowned} is schedule 'nightly'" in asked
    assert system.db.get_schedule(sams) is not None and system.db.get_schedule(unowned) is not None
    # sam owns one of them, so for sam the name is sam's own.
    assert system.call("pause_schedule", member("sam"), schedule="nightly").startswith("Paused schedule 'nightly' (")
    assert system.enabled(sams) is False and system.enabled(unowned) is True

    # Alone under its name, a schedule with no owner is found by it.
    alone = system.unowned("weekly")
    assert system.call("pause_schedule", member("ada"), schedule="weekly").startswith("Paused schedule 'weekly' (")
    assert system.enabled(alone) is False


def test_a_person_who_may_not_delete_is_told_so_before_being_asked_for_an_id(system):
    lees = system.persons_schedule(user="lee", name="daily-report")
    reader = context(["schedules:read"], user="sam")

    refused = system.call("delete_schedule", reader, schedule_id="daily-report", name="daily-report")

    assert refused.startswith("Not done") and "schedules:delete" in refused, refused
    assert "call again with its ID" not in refused and system.db.get_schedule(lees) is not None


def test_an_administrator_by_a_stored_role_stops_what_a_member_cannot(tmp_path):
    from agno.os.auth import resolve_authorization_provider
    from agno.os.authz.provider import AuthorizationContext
    from agno.run import RunContext
    from agno.run.authorization import RunAuthorization

    built = System(tmp_path, stored_admin="ada")
    try:
        _, routine_id = built.routine()

        def signed_in(user):
            # A token with no scopes: what the person may do is read from the role store.
            provider = resolve_authorization_provider(built.os._manager_app)
            person = AuthorizationContext(principal_id=user, scopes=[], claims={"sub": user})
            authority = RunAuthorization(provider, person)
            return RunContext(run_id="chat-run", session_id="chat-session", user_id=user, authorization=authority)

        refused = built.call("pause_schedule", signed_in("sam"), schedule=COMPANY_AUTOMATION_SCHEDULE_ID)
        # This subject can neither read nor change schedules.
        assert refused.replace(COMPANY_AUTOMATION_SCHEDULE_ID, "missing") == built.call(
            "pause_schedule", signed_in("sam"), schedule="missing"
        )
        assert built.enabled(COMPANY_AUTOMATION_SCHEDULE_ID) is True

        paused = built.call("pause_schedule", signed_in("ada"), schedule=COMPANY_AUTOMATION_SCHEDULE_ID)
        assert paused.startswith("Paused Company automation") and AUTOMATION_PAUSED_EFFECT in paused, paused
        assert built.call("resume_schedule", signed_in("ada"), schedule=COMPANY_AUTOMATION_SCHEDULE_ID).startswith(
            "Resumed Company automation"
        )
        assert built.call("pause_schedule", signed_in("ada"), schedule="review").startswith("Paused Routine 'review'")
        assert built.call("delete_schedule", signed_in("ada"), schedule_id=routine_id, name="review").startswith(
            "Deleted Routine 'review'"
        )
        assert built.db.get_schedule(routine_id) is None
    finally:
        built.db.close()


def test_an_administrator_by_a_stored_role_finds_every_schedule_under_user_isolation(tmp_path):
    from agno.os.auth import resolve_authorization_provider
    from agno.os.authz.provider import AuthorizationContext
    from agno.run import RunContext
    from agno.run.authorization import RunAuthorization

    built = System(tmp_path, isolation=True, stored_admin="ada")
    try:
        sams = built.persons_schedule(user="sam", name="nightly")
        provider = resolve_authorization_provider(built.os._manager_app)
        person = AuthorizationContext(principal_id="ada", scopes=[], claims={"sub": "ada"})
        ada = RunContext(
            run_id="chat-run",
            session_id="chat-session",
            user_id="ada",
            authorization=RunAuthorization(provider, person),
        )

        # The Scheduler API shows this administrator every schedule, so a name and an ID both find sam's.
        paused = built.call("pause_schedule", ada, schedule="nightly")
        assert paused.startswith(f"Paused user sam's schedule 'nightly' ({sams})"), paused
        assert built.call("resume_schedule", ada, schedule=sams).startswith("Resumed user sam's schedule 'nightly'")
        assert built.call("pause_schedule", ada, schedule=COMPANY_AUTOMATION_SCHEDULE_ID).startswith("Paused Company")
        assert built.enabled(COMPANY_AUTOMATION_SCHEDULE_ID) is False
        # Another member still sees only their own.
        assert "no schedule has the ID or the name" in built.call("pause_schedule", member("lee"), schedule="nightly")
    finally:
        built.db.close()


@pytest.mark.parametrize("caller", ["routine-run", "task-run", "service-account", "scheduler"])
def test_only_a_person_changes_a_schedule(system, caller):
    schedule_id = system.persons_schedule(user="alice")
    run_context = automated_callers()[caller]

    answer = system.call("pause_schedule", run_context, schedule=schedule_id)

    assert answer.startswith("Not done") and system.enabled(schedule_id) is True, answer


def test_only_delete_requires_confirmation(system):
    schedule_id = system.persons_schedule(user="sam")
    tools = ScheduleControlTools(system.os)
    functions = tools.get_async_functions()
    assert functions["delete_schedule"].requires_confirmation is True
    functions["delete_schedule"].process_entrypoint()
    assert "name" in functions["delete_schedule"].parameters["properties"]["schedule_id"]["description"]
    assert not functions["pause_schedule"].requires_confirmation

    assert tools.pause_schedule(schedule_id, _agno_run_context=admin()).startswith("Paused")
    assert tools.resume_schedule(schedule_id, _agno_run_context=admin()).startswith("Resumed")
    assert system.enabled(schedule_id) is True


def test_without_authorization_every_person_can_stop_every_schedule(tmp_path):
    from agno.run import RunContext

    built = System(tmp_path, authorization=False)
    try:
        nobody = RunContext(run_id="r", session_id="s", user_id="sam", authorization=None)
        assert built.call("pause_schedule", nobody, schedule=COMPANY_AUTOMATION_SCHEDULE_ID).startswith("Paused")
        assert built.enabled(COMPANY_AUTOMATION_SCHEDULE_ID) is False
    finally:
        built.db.close()


def test_without_authorization_chat_looks_up_schedules_for_the_declared_user(tmp_path):
    from agno.run import RunContext
    from agno.scheduler import ScheduleManager

    built = System(tmp_path, isolation=True, authorization=False)
    try:
        schedules = ScheduleManager(built.db)
        own = schedules.create("sam-nightly", "0 2 * * *", "/agents/reader/runs", user_id="sam")
        other = schedules.create("lee-nightly", "0 2 * * *", "/agents/reader/runs", user_id="lee")
        sam = RunContext(run_id="chat", session_id="s", user_id="sam")

        reply = built.call("delete_schedule", sam, schedule_id=other.name)
        assert "no schedule has the ID or the name" in reply
        assert built.call("delete_schedule", sam, schedule_id=other.id).startswith("Not done")
        assert built.enabled(other.id) is True

        assert built.call("pause_schedule", sam, schedule=own.name).startswith("Paused")
        assert built.enabled(own.id) is False
        assert built.call("resume_schedule", sam, schedule=own.id).startswith("Resumed")
        assert built.enabled(own.id) is True
    finally:
        built.db.close()


# ------------------------------------------------------------------ Platform Builder's schedule tools


@pytest.mark.parametrize("tool", ["get_schedule", "disable_schedule", "enable_schedule", "delete_schedule"])
@pytest.mark.parametrize("asynchronous", [False, True])
def test_platform_builder_says_a_schedule_is_another_users_and_not_missing(system, tool, asynchronous):
    schedule_id = system.persons_schedule(user="sam")
    tools = SchedulerTools(db=system.db, user_isolation=False)
    lee = context(MEMBER, user="lee")

    def answer(identifier):
        if asynchronous:
            return json.loads(asyncio.run(getattr(tools, "a" + tool)(identifier, run_context=lee)))
        return json.loads(getattr(tools, tool)(identifier, run_context=lee))

    theirs = answer(schedule_id)
    assert theirs["error_type"] == "not_owner" and "belongs to user sam" in theirs["error"], theirs
    assert system.db.get_schedule(schedule_id)["enabled"] is True
    assert "not found" in answer("no-such-schedule")["error"]


def test_member_can_use_spoken_names_for_personal_schedules_and_company_routines(isolated):
    personal = isolated.persons_schedule(name="weekly-digest")
    _, routine = isolated.routine(name="daily-check")
    assert isolated.call("pause_schedule", member(), schedule="weekly digest").startswith("Paused")
    assert not isolated.enabled(personal)
    assert isolated.call("resume_schedule", member(), schedule="Weekly Digest").startswith("Resumed")
    assert isolated.enabled(personal)
    assert isolated.call("pause_schedule", member(), schedule=f" {personal} ").startswith("Paused")
    assert isolated.call("delete_schedule", member(), schedule_id="weekly digest", name="weekly digest").startswith(
        "Deleted"
    )
    assert isolated.db.get_schedule(personal) is None
    another = isolated.persons_schedule(name="weekly-digest")
    assert isolated.call("delete_schedule", member(), schedule_id=another, name="Weekly Digest").startswith("Deleted")
    assert isolated.call("pause_schedule", context(ROUTINE_WRITER), schedule="daily check").startswith("Paused Routine")
    assert not isolated.enabled(routine)


def test_literal_spacing_selects_one_schedule_and_ambiguous_spoken_names_change_neither(system):
    first = system.persons_schedule(name="daily  report")
    second = system.persons_schedule(name="daily report")
    assert system.call("pause_schedule", member(), schedule="daily  report").startswith("Paused")
    assert not system.enabled(first) and system.enabled(second)
    refused = system.call("delete_schedule", member(), schedule_id=second, name="daily  report")
    assert refused.startswith("Not done") and system.enabled(second)
    ambiguous = system.call("delete_schedule", member(), schedule_id="daily-report", name="daily-report")
    assert ambiguous.startswith("Not done") and first in ambiguous and second in ambiguous
    assert not system.enabled(first) and system.enabled(second)
    assert system.call("delete_schedule", member(), schedule_id="daily  report", name="daily  report").startswith(
        "Deleted"
    )
    assert system.db.get_schedule(first) is None and system.enabled(second)


def test_personal_goal_metadata_is_application_data(system):
    personal = system.persons_schedule(name="notes", metadata={"goal_id": 42})
    other = system.persons_schedule(name="weekly-report")
    assert system.call("pause_schedule", member(), schedule="weekly report").startswith("Paused")
    assert not system.enabled(other)
    assert system.call("pause_schedule", member(), schedule="notes").startswith("Paused schedule 'notes'")
    assert not system.enabled(personal)


@pytest.mark.parametrize("manual_layer", [False, True])
def test_http_and_chat_apply_custom_schedule_and_routine_route_permissions(system, manual_layer):
    from agno.os.middleware.jwt import AuthMiddleware

    app = system.os._manager_app
    extra_scope = "operations:approve"
    routes = {
        "POST /schedules/*/disable": ["schedules:write", extra_scope],
        "POST /schedules/*/enable": ["schedules:write", extra_scope],
        "DELETE /schedules/*": ["schedules:delete", extra_scope],
        "POST /company/routines/*/pause": ["routines:write", "schedules:write", extra_scope],
        "POST /company/routines/*/resume": ["routines:write", "schedules:write", extra_scope],
    }
    if manual_layer:
        app.add_middleware(AuthMiddleware, verification_keys=[SECRET], algorithm="HS256", scope_mappings=routes)
    else:
        app.state.scope_mappings.update(routes)
    personal = system.persons_schedule()
    _, routine = system.routine()
    writer = context(ROUTINE_WRITER, user="sam")
    approved = context([*ROUTINE_WRITER, extra_scope], user="sam")
    for path, tool, identifier, key in [
        (f"/schedules/{personal}/disable", "pause_schedule", personal, "schedule"),
        (f"/company/routines/{routine}/pause", "pause_schedule", routine, "schedule"),
        (f"/schedules/{personal}/enable", "resume_schedule", personal, "schedule"),
        (f"/company/routines/{routine}/resume", "resume_schedule", routine, "schedule"),
        (f"/schedules/{personal}", "delete_schedule", personal, "schedule_id"),
    ]:
        before = system.enabled(identifier)
        method = "DELETE" if tool == "delete_schedule" else "POST"
        assert system.client.request(method, path, headers=headers(ROUTINE_WRITER, user="sam")).status_code == 403
        reply = system.call(tool, writer, **{key: identifier})
        assert reply.startswith("Not done") and extra_scope in reply
        assert system.enabled(identifier) == before
        assert not system.call(tool, approved, **{key: identifier}).startswith("Not done")
        assert (
            system.enabled(identifier)
            == {"pause_schedule": False, "resume_schedule": True, "delete_schedule": None}[tool]
        )


def test_custom_route_permission_can_replace_the_default(system):
    schedule_id = system.persons_schedule()
    system.os._manager_app.state.scope_mappings["POST /schedules/*/disable"] = ["operations:stop"]
    actor = context(["operations:stop"], user="sam")
    assert system.call("pause_schedule", actor, schedule=schedule_id).startswith("Paused")
    assert not system.enabled(schedule_id)


def test_slack_role_can_resume_only_a_schedule_whose_target_it_can_run(tmp_path):
    pytest.importorskip("slack_bolt")
    from agno.os.interfaces.slack.security import principal_authorization
    from agno.run import RunContext
    from agno.scheduler import ScheduleManager

    roles = {"scheduler": ["schedules:write"], "reader-runner": ["agents:reader:run"]}
    built = System(tmp_path, isolation=True, roles=roles)
    try:
        own = ScheduleManager(built.db).create("weekly", "0 2 * * *", "/agents/reader/runs", user_id="sam")

        def slack_user(roles):
            auth = principal_authorization(built.os._manager_app, "sam", roles)
            return RunContext(run_id="r", session_id="s", user_id="sam", authorization=auth)

        scheduler = slack_user(["scheduler"])
        assert built.call("pause_schedule", scheduler, schedule=own.id).startswith("Paused")
        assert "agents:run" in built.call("resume_schedule", scheduler, schedule=own.id)
        assert not built.enabled(own.id)
        assert built.call("resume_schedule", slack_user(["scheduler", "reader-runner"]), schedule=own.id).startswith(
            "Resumed"
        )
        assert built.enabled(own.id)
    finally:
        built.db.close()


@pytest.mark.parametrize("auth_mode", ["off", "agent_os", "manual"])
@pytest.mark.parametrize("asynchronous", [False, True])
def test_platform_builder_keeps_hidden_and_missing_schedules_indistinguishable(tmp_path, asynchronous, auth_mode):
    from agno.os import OSManager
    from agno.os.middleware.jwt import AuthMiddleware
    from agno.run import RunContext
    from agno.scheduler import ScheduleManager
    from agno.tools.studio import StudioTools
    from tests.unit.os.test_manager import OfflineModel

    db = SqliteDb(db_file=str(tmp_path / "builder.db"))
    try:
        os = AgentOS(
            db=db,
            user_isolation=auth_mode != "manual",
            authorization=Authorization(verification_keys=[SECRET], algorithm="HS256")
            if auth_mode == "agent_os"
            else False,
            manager=OSManager(model=OfflineModel(), access_docs=False),
            telemetry=False,
        )
        app = os.get_app()
        os._manager_app = app
        if auth_mode == "manual":
            app.add_middleware(
                AuthMiddleware, verification_keys=[SECRET], algorithm="HS256", authorization=True, user_isolation=True
            )
        schedule = ScheduleManager(db).create("nightly", "0 2 * * *", "/agents/reader/runs", user_id="sam")
        studio = next(tool for tool in os._manager.builder.tools if isinstance(tool, StudioTools))
        functions = studio.get_async_functions() if asynchronous else studio.get_functions()
        lee = member("lee") if auth_mode != "off" else RunContext(run_id="r", session_id="s", user_id="lee")

        chat = ScheduleControlTools(os)
        refused = asyncio.run(chat.apause_schedule(schedule.id, _agno_run_context=lee))
        assert "no schedule has the ID or the name" in refused

        def answer(name, identifier):
            result = functions[name].entrypoint(schedule_id=identifier, run_context=lee)
            return json.loads(asyncio.run(result) if asynchronous else result)

        for name in (
            "get_schedule",
            "disable_schedule",
            "enable_schedule",
            "delete_schedule",
            "trigger_schedule",
            "get_schedule_runs",
        ):
            hidden = answer(name, schedule.id)
            assert "not found" in hidden["error"]
            assert hidden["error"].replace(schedule.id, "missing-id") == answer(name, "missing-id")["error"]
            assert "error_type" not in hidden
            assert db.get_schedule(schedule.id)["enabled"] is True
    finally:
        db.close()


def test_spoken_name_cannot_change_a_teammates_schedule_when_the_caller_has_a_match(system):
    own = system.persons_schedule(name="weekly-digest")
    other = system.persons_schedule(user="lee", name="weekly digest")
    for tool, key in (("pause_schedule", "schedule"), ("delete_schedule", "schedule_id")):
        answer = system.call(tool, member(), **{key: "weekly digest"})
        assert own in answer and other in answer
        assert system.enabled(own) and system.enabled(other)


def test_choices_only_include_schedules_the_caller_can_read_or_change(system):
    own = system.persons_schedule(name="review")
    _, routine = system.routine(name="review", goal="Private Goal")
    nobody = context([], user="sam")
    for key in ("review", routine, own):
        reply = system.call("pause_schedule", nobody, schedule=key)
        assert reply.replace(key, "input") == system.call("pause_schedule", nobody, schedule="input")
        assert "Private Goal" not in reply
    writer = context(["schedules:write"], user="sam")
    reply = system.call("pause_schedule", writer, schedule="review")
    assert reply.startswith("Paused schedule") and not system.enabled(own) and system.enabled(routine)
    assert "Private Goal" not in reply


@pytest.mark.parametrize("studio", [False, True])
def test_standalone_schedule_toolkits_keep_the_default_owner_filter(system, studio):
    from agno.tools.studio import StudioTools

    schedule_id = system.persons_schedule(user="lee")
    tools = (
        StudioTools(registry=system.os.registry, db=system.db, schedules=True)
        if studio
        else SchedulerTools(db=system.db)
    )
    for asynchronous in (False, True):
        functions = tools.get_async_functions() if asynchronous else tools.get_functions()
        call = functions["get_schedule"].entrypoint

        def answer(identifier):
            result = call(schedule_id=identifier, run_context=member())
            return asyncio.run(result) if asynchronous else result

        assert answer(schedule_id).replace(schedule_id, "missing") == answer("missing")


@pytest.mark.parametrize("asynchronous", [False, True])
def test_direct_manager_schedule_control_and_confirmation(tmp_path, asynchronous):
    from agno.os import OSManager
    from agno.scheduler import ScheduleManager
    from tests.unit.os.test_manager_tool_permissions import OneToolModel

    db = SqliteDb(db_file=str(tmp_path / "direct.db"))
    try:
        schedules = ScheduleManager(db)
        first = schedules.create("weekly", "0 9 * * *", "/agents/reader/runs", user_id="sam")
        other = schedules.create("weekly", "0 9 * * *", "/agents/reader/runs", user_id="lee")
        model = OneToolModel("pause_schedule", {"schedule": "weekly"})
        os = AgentOS(db=db, manager=OSManager(model=model, access_docs=False), telemetry=False)

        def run(tool, args):
            os.manager.model = OneToolModel(tool, args)
            if asynchronous:
                return asyncio.run(os.manager.arun("Execute", user_id="sam"))
            return os.manager.run("Execute", user_id="sam")

        assert run("pause_schedule", {"schedule": "weekly"}).content.startswith("Paused")
        assert not schedules.get(first.id).enabled and schedules.get(other.id).enabled
        assert run("resume_schedule", {"schedule": first.id}).content.startswith("Resumed")
        assert schedules.get(first.id).enabled
        refused = run("delete_schedule", {"schedule_id": other.id})
        assert not refused.is_paused and "Not done" in refused.content
        paused = run("delete_schedule", {"schedule_id": "weekly"})
        assert paused.is_paused and len(paused.requirements) == 1
        requirement = paused.requirements[0]
        args = requirement.tool_execution.tool_args
        assert args["schedule_id"] == first.id and args["name"] == "weekly" and "Owner: sam" in args["details"]
        requirement.confirm()
        # Reload the paused run from storage as a separate confirmation request does.
        resume = dict(run_id=paused.run_id, session_id=paused.session_id, requirements=[requirement], user_id="sam")
        if asynchronous:
            result = asyncio.run(os.manager.acontinue_run(**resume))
        else:
            result = os.manager.continue_run(**resume)
        assert result.content.startswith("Deleted") and schedules.get(first.id) is None
        assert schedules.get(other.id).enabled
    finally:
        db.close()


def test_declaration_warning_and_identity_survive_confirmation(system):
    from agno.company.bootstrap import _start_company
    from agno.company.declarations import Goal, Routine

    system.os.company.goals = [
        Goal(
            name="Operations",
            routines=[
                Routine(
                    name="declared",
                    executor_type="agent",
                    executor_id="reader",
                    instructions="Review",
                    cron_expr="0 9 * * *",
                )
            ],
        )
    ]
    asyncio.run(_start_company(system.os))
    tools = ScheduleControlTools(system.os)
    prepared = asyncio.run(tools._prepare_delete({"schedule_id": "declared"}, admin()))
    assert "will recreate it at startup" in prepared["details"] and "stopped across restarts" in prepared["details"]
    answer = asyncio.run(tools.adelete_schedule(**prepared, _agno_run_context=admin()))
    assert answer.startswith("Deleted") and "will recreate" in answer
    asyncio.run(_start_company(system.os))
    replacement = asyncio.run(tools._prepare_delete({"schedule_id": "declared"}, admin()))
    assert replacement["schedule_id"] != prepared["schedule_id"] and system.enabled(replacement["schedule_id"])
    assert asyncio.run(tools.adelete_schedule(**prepared, _agno_run_context=admin())).startswith("Not done")
    assert system.enabled(replacement["schedule_id"])


@pytest.mark.parametrize("asynchronous", [False, True])
def test_manager_disambiguates_before_confirmation_and_rechecks_access(system, asynchronous):
    from agno.os import OSManager
    from agno.run.authorization import authorization_scope
    from tests.unit.os.test_manager_tool_permissions import OneToolModel

    sam = system.persons_schedule(user="sam", name="weekly")
    lee = system.persons_schedule(user="lee", name="weekly")
    model = OneToolModel("delete_schedule", {"schedule_id": "weekly"})
    os = AgentOS(
        db=system.db,
        manager=OSManager(model=model, access_docs=False),
        authorization=Authorization(verification_keys=[SECRET], algorithm="HS256"),
        telemetry=False,
    )
    os._manager_app = os.get_app()

    def run(args, scopes):
        os.manager.model = OneToolModel("delete_schedule", args)
        with authorization_scope(lambda: context(scopes, user="ada").authorization):
            if asynchronous:
                return asyncio.run(os.manager.arun("Delete weekly", user_id="ada"))
            return os.manager.run("Delete weekly", user_id="ada")

    ambiguous = run({"schedule_id": "weekly"}, MEMBER)
    assert not ambiguous.is_paused and sam in ambiguous.content and lee in ambiguous.content
    hidden = run({"schedule_id": "weekly"}, [])
    assert not hidden.is_paused and sam not in hidden.content and lee not in hidden.content
    assert "Not done" in hidden.content
    paused = run({"schedule_id": lee}, MEMBER)
    assert paused.is_paused and len(paused.requirements) == 1
    requirement = paused.requirements[0]
    args = requirement.tool_execution.tool_args
    assert args["schedule_id"] == lee and "Owner: lee" in args["details"]
    requirement.confirm()
    with authorization_scope(lambda: context(["schedules:read"], user="ada").authorization):
        if asynchronous:
            result = asyncio.run(os.manager.acontinue_run(run_response=paused, user_id="ada"))
        else:
            result = os.manager.continue_run(run_response=paused, user_id="ada")
    assert "schedules:delete" in result.content and system.enabled(sam) and system.enabled(lee)


class Executor:
    """Stands in for the scheduler's executor: it records the run, then ends it or leaves it going."""

    def __init__(self, db, ends=True, status="success", error=None, raises=None):
        self.db, self.ends, self.status, self.error, self.raises = db, ends, status, error, raises
        self.started = []
        self.finished = []
        self.end = None

    async def execute(self, schedule, db, release_schedule=True):
        from agno.scheduler.run_id import new_schedule_run_id

        self.started.append(schedule)
        run = {
            "id": new_schedule_run_id(),
            "schedule_id": schedule["id"],
            "attempt": 1,
            "triggered_at": 1,
            "status": "running",
            "run_id": "run-1",
            "session_id": "session-1",
            "user_id": schedule.get("user_id"),
            "created_at": 1,
        }
        self.db.create_schedule_run(run)
        if not self.ends:
            self.end = asyncio.Event()
            await self.end.wait()
        if self.raises is not None:
            raise self.raises
        self.finished.append(schedule["id"])
        return {**run, "status": self.status, "error": self.error}


def executor(system, **options):
    from agno.scheduler import SchedulePoller

    state = system.os._manager_app.state
    state.scheduler_executor = Executor(system.db, **options)
    # Not started, so it claims nothing. It holds the runs that chat starts.
    state.scheduler_poller = SchedulePoller(db=system.db, executor=state.scheduler_executor)
    return state.scheduler_executor


writer = lambda user="sam": context(ROUTINE_WRITER, user=user)  # noqa: E731


def test_a_person_with_the_routine_permissions_runs_a_routine_and_the_tool_does_not_wait(system):
    _, routine_id = system.routine()
    runs = executor(system, ends=False)

    answer = system.call("run_routine", writer(), routine="review")

    assert answer.startswith(f"Started Routine 'review' of Goal 'Docs' ({routine_id}), run run-1."), answer
    assert "has not ended" in answer and "from before this run" in answer, answer
    assert "listed as Tasks under Goal 'Docs'" in answer and "when the run ends" in answer, answer
    # The run is the caller's, as it is when the caller triggers the Routine over the API.
    assert [(run["id"], run["user_id"]) for run in runs.started] == [(routine_id, "sam")]
    assert runs.finished == []


def test_a_run_started_from_chat_goes_on_after_the_tool_has_answered(system):
    _, routine_id = system.routine()
    runs = executor(system, ends=False)

    async def chat():
        held = system.os._manager_app.state.scheduler_poller._in_flight
        answer = await ScheduleControlTools(system.os).arun_routine(routine_id, _agno_run_context=writer())
        going = list(held)
        runs.end.set()
        await asyncio.gather(*going)
        return answer, going, list(held)

    answer, going, left = asyncio.run(chat())

    assert answer.startswith("Started") and len(going) == 1 and left == []
    assert runs.finished == [routine_id]


def test_a_run_that_fails_after_the_tool_has_answered_is_logged(system, monkeypatch):
    from agno.os.manager import schedule_control

    logged = []
    monkeypatch.setattr(schedule_control, "log_error", logged.append)
    _, routine_id = system.routine()
    runs = executor(system, ends=False, raises=RuntimeError("the database is gone"))

    async def chat():
        answer = await ScheduleControlTools(system.os).arun_routine(routine_id, _agno_run_context=writer())
        going = list(system.os._manager_app.state.scheduler_poller._in_flight)
        runs.end.set()
        await asyncio.gather(*going, return_exceptions=True)
        return answer

    assert asyncio.run(chat()).startswith("Started")
    assert len(logged) == 1 and routine_id in logged[0] and "the database is gone" in logged[0], logged


def test_a_run_started_from_chat_is_stopped_when_the_scheduler_stops(system, monkeypatch):
    from agno.os.manager import schedule_control
    from agno.scheduler import ScheduleExecutor, SchedulePoller

    class NeverEnds(ScheduleExecutor):
        async def _call_endpoint(self, schedule):
            await asyncio.Event().wait()

    # This executor records no run ID, so the tool would wait its whole time for one.
    monkeypatch.setattr(schedule_control, "RUN_START_WAIT_SECONDS", 0.5)
    _, routine_id = system.routine()
    state = system.os._manager_app.state
    state.scheduler_executor = NeverEnds(base_url="http://testserver", internal_service_token="token")
    state.scheduler_poller = SchedulePoller(db=system.db, executor=state.scheduler_executor)

    async def serve():
        answer = await ScheduleControlTools(system.os).arun_routine(routine_id, _agno_run_context=writer())
        going = list(state.scheduler_poller._in_flight)
        # AgentOS stops the scheduler at shutdown.
        await state.scheduler_poller.stop()
        return answer, going, system.db.get_schedule_runs(routine_id)[0][0]["status"]

    answer, going, status = asyncio.run(serve())

    assert answer.startswith("Started") and len(going) == 1 and going[0].cancelled()
    assert status == "cancelled"


def test_a_run_that_has_already_ended_is_reported_as_it_ended(system):
    _, routine_id = system.routine()
    executor(system)
    ran = system.call("run_routine", admin(), routine=routine_id)
    assert ran.startswith("Ran Routine 'review' of Goal 'Docs'") and "has ended" in ran, ran
    assert "list_company_tasks" in ran, ran

    executor(system, status="failed", error="the executor refused the run")
    failed = system.call("run_routine", admin(), routine=routine_id)
    assert "ended as failed: the executor refused the run" in failed and not failed.startswith("Started"), failed


# The Routine the template declares, and how people ask for it.
TEMPLATE_ROUTINE = dict(name="agentos-maintenance", cron="0 9 * * 1", goal="AgentOS maintenance")


@pytest.mark.parametrize(
    "said",
    [
        "the weekly AgentOS maintenance Routine",
        "weekly AgentOS maintenance",
        "the maintenance Routine",
        "the weekly maintenance",
        "agentos maintenance",
        "AgentOS Maintenance",
        "agentos-maintenance",
    ],
)
def test_a_routine_is_run_by_the_name_a_person_says(system, said):
    _, routine_id = system.routine(**TEMPLATE_ROUTINE)
    system.routine(name="docs-review", goal="Docs")
    runs = executor(system)

    answer = system.call("run_routine", admin(), routine=said)

    assert answer.startswith(f"Ran Routine 'agentos-maintenance' of Goal 'AgentOS maintenance' ({routine_id})"), answer
    assert [run["id"] for run in runs.started] == [routine_id]


@pytest.mark.parametrize("said", ["the billing Routine", "the docs maintenance Routine", "the weekly Routine", "the"])
def test_words_that_are_in_no_routine_name_run_nothing(system, said):
    system.routine(**TEMPLATE_ROUTINE)
    runs = executor(system)

    answer = system.call("run_routine", admin(), routine=said)

    assert answer.startswith("Not done: no Routine has the ID or the name"), answer
    assert runs.started == []


@pytest.mark.parametrize(
    ("names", "said", "meant"),
    [
        # Nothing said tells them apart.
        (("weekly-maintenance", "monthly-maintenance"), "the maintenance Routine", None),
        (("agentos-maintenance", "docs-maintenance"), "the weekly maintenance", None),
        (("agentos-maintenance", "agentos-maintenance"), "the weekly AgentOS maintenance Routine", None),
        # One name holds more of what was said.
        (("weekly-maintenance", "monthly-maintenance"), "the weekly maintenance Routine", 0),
        (("agentos-maintenance", "docs-maintenance"), "the weekly AgentOS maintenance Routine", 0),
        # One name was said whole.
        (("maintenance", "agentos-maintenance"), "the maintenance Routine", 0),
        (("maintenance", "agentos-maintenance"), "the AgentOS maintenance Routine", 1),
    ],
)
def test_one_of_two_routines_is_run_only_when_what_was_said_tells_them_apart(system, names, said, meant):
    ids = [system.routine(name=name, goal=goal)[1] for name, goal in zip(names, ("Docs", "Site"))]
    runs = executor(system)

    answer = system.call("run_routine", admin(), routine=said)

    if meant is None:
        assert answer.startswith("Not done: 2 Routines match") and "which one to run" in answer, answer
        for routine_id, name, goal in zip(ids, names, ("Docs", "Site")):
            assert f"{routine_id} is Routine '{name}' of Goal '{goal}'" in answer, answer
        assert runs.started == []
    else:
        assert answer.startswith(f"Ran Routine '{names[meant]}'") and f"({ids[meant]})" in answer, answer
        assert [run["id"] for run in runs.started] == [ids[meant]]


@pytest.mark.parametrize(
    ("live", "archived", "said"),
    [
        # The archived Routine's whole name was said, and the live one's was not.
        (("agentos-maintenance", "AgentOS maintenance"), ("maintenance", "Old"), "the maintenance Routine"),
        (("maintenance", "Site"), ("maintenance", "Docs"), "maintenance"),
    ],
)
def test_a_name_does_not_mean_an_archived_routine(system, live, archived, said):
    _, live_id = system.routine(name=live[0], goal=live[1])
    _, archived_id = system.routine(name=archived[0], goal=archived[1])
    archive = system.client.post(f"/company/routines/{archived_id}/archive", headers=headers(ADMIN, user="ada"))
    assert archive.status_code == 200, archive.text
    runs = executor(system)

    answer = system.call("run_routine", admin(), routine=said)
    by_id = system.call("run_routine", admin(), routine=archived_id)

    assert answer.startswith(f"Ran Routine '{live[0]}' of Goal '{live[1]}' ({live_id})"), answer
    assert by_id.startswith(f"Not done: Routine '{archived[0]}' of Goal '{archived[1]}' ({archived_id}) is archived")
    assert [run["id"] for run in runs.started] == [live_id]


def test_a_persons_schedule_with_the_same_words_does_not_hide_the_routine(system):
    _, routine_id = system.routine(**TEMPLATE_ROUTINE)
    system.persons_schedule(user="ada", name="weekly maintenance")
    runs = executor(system)

    assert system.call("run_routine", admin(), routine="weekly maintenance").startswith("Ran Routine")
    assert [run["id"] for run in runs.started] == [routine_id]


@pytest.mark.parametrize("missing", ["routines:write", "schedules:write", "agents:run"])
def test_a_person_who_may_not_trigger_a_routine_over_the_api_does_not_run_it_in_chat(system, missing):
    # The route needs routines:write and schedules:write, and the caller must be allowed to run the executor.
    _, routine_id = system.routine()
    runs = executor(system)
    scopes = [scope for scope in ROUTINE_WRITER if scope != missing]

    over_the_api = system.client.post(f"/company/routines/{routine_id}/trigger", headers=headers(scopes, user="sam"))
    in_chat = system.call("run_routine", context(scopes, user="sam"), routine="review")

    assert over_the_api.status_code == 403, over_the_api.text
    assert in_chat.startswith("Not done") and missing.split(":")[0] in in_chat, in_chat
    assert runs.started == [] and system.db.get_schedule_runs(routine_id)[1] == 0


def test_a_person_who_cannot_read_routines_is_not_told_one_exists(system):
    _, routine_id = system.routine()
    runs = executor(system)

    hidden = system.call("run_routine", context(["schedules:read"], user="sam"), routine="review")

    assert hidden.startswith("Not done: no Routine has") and routine_id not in hidden, hidden
    assert runs.started == []


def test_a_run_started_in_chat_has_the_authority_of_one_started_over_the_api(system):
    from agno.company.routines import _RoutineAuthorization
    from agno.os.authz.run_context import restore_authorization
    from agno.run.authorization import AUTHORIZATION_KEY

    _, routine_id = system.routine()
    runs = executor(system)
    over_the_api = system.client.post(
        f"/company/routines/{routine_id}/trigger", headers=headers(ROUTINE_WRITER, user="sam")
    )
    assert over_the_api.status_code == 200, over_the_api.text
    assert system.call("run_routine", writer(), routine=routine_id).startswith("Ran")

    api, chat = [run["payload"][AUTHORIZATION_KEY] for run in runs.started]
    for key in ("enforce_tools", "service_account"):
        assert chat[key] == api[key], key
    for key in ("principal_id", "scopes"):
        assert chat["context"][key] == api["context"][key], key
    assert [run["user_id"] for run in runs.started] == ["sam", "sam"]

    # The scheduler runs the Routine under this authority: the person's permissions and no more, checked on every tool.
    routine_run = restore_authorization(system.os._manager_app, {**chat, "company_routine": True})
    assert isinstance(routine_run, _RoutineAuthorization) and routine_run.enforce_tools is True
    assert routine_run.context.scopes == ROUTINE_WRITER
    with pytest.raises(PermissionError):
        routine_run.require("agent_os", "admin")
    with pytest.raises(PermissionError):
        routine_run.require("schedules", "write")


def test_a_paused_routine_is_not_run_and_the_person_is_told_what_paused_it(system):
    goal_id, routine_id = system.routine()
    runs = executor(system)
    assert system.call("pause_schedule", admin(), schedule=routine_id).startswith("Paused")

    answer = system.call("run_routine", writer(), routine="review")

    assert answer.startswith(f"Not done: Routine 'review' of Goal 'Docs' ({routine_id}) is paused"), answer
    assert "A person paused it" in answer and "Resume it only if they ask" in answer
    assert runs.started == [] and system.enabled(routine_id) is False

    # A Routine AgentOS paused with its Goal stays paused when the Goal is restored.
    ada = headers(ADMIN, user="ada")
    assert system.call("resume_schedule", admin(), schedule=routine_id).startswith("Resumed")
    assert system.client.delete("/company/goals/" + goal_id, headers=ada).status_code == 204
    archived = system.call("run_routine", admin(), routine=routine_id)
    assert archived.startswith("Not done") and "does not run while its Goal is archived" in archived, archived
    assert system.client.post(f"/company/goals/{goal_id}/restore", headers=ada).status_code == 200
    restored = system.call("run_routine", admin(), routine=routine_id)
    assert "is paused" in restored and "AgentOS paused it when its Goal was archived" in restored, restored
    assert runs.started == [] and system.enabled(routine_id) is False


def test_a_routine_with_auto_accept_is_run_only_by_the_person_who_authorized_it(system):
    goal_id, routine_id = system.routine()
    ada = headers(ADMIN, user="ada")
    policy = {"auto_accept": {"default_executor": "reader"}}
    turned_on = system.client.patch(f"/company/routines/{routine_id}", json=policy, headers=ada)
    assert turned_on.status_code == 200, turned_on.text
    assert system.db.get_schedule(routine_id)["payload"]["metadata"]["auto_accept"]
    runs = executor(system)
    route = f"/company/routines/{routine_id}/trigger"

    assert system.client.post(route, headers=headers(ROUTINE_WRITER, user="sam")).status_code == 403
    refused = system.call("run_routine", writer(), routine=routine_id)
    assert refused == "Not done: Only the user who authorized automatic acceptance may run this Routine"
    assert runs.started == []
    assert system.call("run_routine", context(ROUTINE_WRITER, user="ada"), routine=routine_id).startswith("Ran")


def test_without_authorization_a_person_runs_a_routine(tmp_path):
    from agno.run import RunContext

    built = System(tmp_path, authorization=False)
    try:
        _, routine_id = built.routine()
        runs = executor(built)
        nobody = RunContext(run_id="r", session_id="s", user_id="sam", authorization=None)
        assert built.call("run_routine", nobody, routine="review").startswith("Ran Routine 'review'")
        assert [run["id"] for run in runs.started] == [routine_id]
    finally:
        built.db.close()


def test_only_a_routine_is_run(system):
    system.persons_schedule(user="sam", name="nightly")
    system.orphan()
    runs = executor(system)

    assert system.call("run_routine", member(), routine="nightly").startswith("Not done: no Routine has")
    assert "names no Goal, so it cannot run" in system.call("run_routine", admin(), routine="orphan")
    automation = system.call("run_routine", admin(), routine=COMPANY_AUTOMATION_SCHEDULE_ID)
    assert automation.startswith("Not done: no Routine has"), automation
    assert runs.started == []


@pytest.mark.parametrize("caller", ["routine-run", "task-run", "service-account", "scheduler"])
def test_only_a_person_runs_a_routine(system, caller):
    _, routine_id = system.routine()
    runs = executor(system)

    answer = system.call("run_routine", automated_callers()[caller], routine=routine_id)

    assert answer.startswith("Not done") and runs.started == [], answer


def test_a_routine_is_not_run_where_the_scheduler_is_not_running(system):
    _, routine_id = system.routine()

    answer = system.call("run_routine", admin(), routine=routine_id)

    assert answer == "Not done: Scheduler is not running"
    assert system.db.get_schedule_runs(routine_id)[1] == 0


def test_run_routine_is_offered_with_company_and_needs_an_asynchronous_run(system, tmp_path):
    tools = ScheduleControlTools(system.os)
    assert (
        "run_routine" in tools.get_async_functions()
        and not tools.get_async_functions()["run_routine"].requires_confirmation
    )
    assert tools.run_routine("review", _agno_run_context=admin()).startswith("Running a Routine needs an asynchronous")

    db = SqliteDb(db_file=str(tmp_path / "no-company.db"))
    plain = AgentOS(db=db, agents=[Agent(id="reader", db=db, telemetry=False)], telemetry=False)
    assert "run_routine" not in ScheduleControlTools(plain).get_async_functions()
    db.close()
