"""cron is the public name of a cron expression. cron_expr, its earlier name, is still accepted."""

import inspect
import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from agno.agent import Agent
from agno.company import Goal, Routine
from agno.company.manager import CompanyManager
from agno.db.schemas.scheduler import Schedule
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS, CompanyConfig
from agno.registry import Registry
from agno.run import RunContext
from agno.scheduler import ScheduleManager
from agno.tools.company import CompanyTools

DAILY = "0 9 * * *"
NIGHTLY = "0 2 * * *"
DIFFER = "cron and cron_expr are two names for the same value"

# One value under the new name, under the earlier name, and under both.
ONE_VALUE = [{"cron": DAILY}, {"cron_expr": DAILY}, {"cron": DAILY, "cron_expr": DAILY}]


@pytest.fixture
def system(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    os = AgentOS(db=db, agents=[Agent(id="reader", telemetry=False)], company=CompanyConfig(), telemetry=False)
    with TestClient(os.get_app()) as client:
        yield client, os, db
    db.close()


def _schedule_body(**fields):
    return dict(name="nightly", endpoint="/agents/reader/runs", payload={"message": "Run"}, **fields)


def _routine_body(client, **fields):
    goal = client.post("/company/goals", json={"name": "Docs"}).json()
    return dict(
        goal_id=goal["id"],
        name="review",
        executor_type="agent",
        executor_id="reader",
        instructions="Review the docs.",
        **fields,
    )


# -- Python: Routine and CompanyConfig --


@pytest.mark.parametrize("names", ONE_VALUE)
def test_routine_takes_either_name(names):
    routine = Routine(name="review", instructions="Review the docs.", **names)
    assert routine.cron == DAILY
    assert routine.cron_expr == DAILY


def test_routine_refuses_two_different_values():
    with pytest.raises(ValidationError, match=DIFFER):
        Routine(name="review", instructions="Review the docs.", cron=DAILY, cron_expr=NIGHTLY)


def test_routine_checks_the_expression_under_the_new_name():
    with pytest.raises(ValidationError, match="Invalid cron expression"):
        Routine(name="review", instructions="Review the docs.", cron="every morning")


def test_routine_without_a_cron_is_on_demand():
    routine = Routine(name="review", instructions="Review the docs.")
    assert routine.cron is None
    assert routine.cron_expr is None


@pytest.mark.parametrize("names", ONE_VALUE)
def test_company_config_takes_either_name(names):
    config = CompanyConfig(**names)
    assert config.cron == DAILY
    assert config.cron_expr == DAILY


def test_company_config_defaults_to_hourly():
    assert CompanyConfig().cron == "0 * * * *"


def test_company_config_refuses_two_different_values():
    with pytest.raises(ValueError, match=DIFFER):
        CompanyConfig(cron=DAILY, cron_expr=NIGHTLY)


def test_company_config_copy_keeps_the_cron():
    from dataclasses import replace

    config = CompanyConfig(cron=DAILY)
    assert replace(config, name="Acme").cron == DAILY
    assert replace(config, cron=NIGHTLY).cron == NIGHTLY
    assert replace(config, cron_expr=DAILY).cron == DAILY
    # A copy passes the cron it copies, so a different value under the earlier name is refused.
    for copied in (config, CompanyConfig()):
        with pytest.raises(ValueError, match=DIFFER):
            replace(copied, cron_expr=NIGHTLY)


HOURLY = "0 * * * *"
EVERY_MINUTE = "* * * * *"


@pytest.mark.parametrize("names", [{"cron": None}, {"cron_expr": None}, {"cron": None, "cron_expr": None}])
def test_company_config_refuses_a_cron_given_as_none(names):
    # CompanyConfig(cron_expr=os.getenv("COMPANY_CRON")) with the variable unset must not start hourly automation.
    with pytest.raises(ValueError, match="cron must be a cron expression"):
        CompanyConfig(**names)


@pytest.mark.parametrize(
    "names",
    [
        {"cron": HOURLY, "cron_expr": EVERY_MINUTE},
        {"cron": EVERY_MINUTE, "cron_expr": HOURLY},
        {"cron": None, "cron_expr": DAILY},
        {"cron": DAILY, "cron_expr": None},
    ],
)
def test_company_config_refuses_two_different_values_when_one_is_the_default_or_none(names):
    with pytest.raises(ValueError, match=DIFFER):
        CompanyConfig(**names)


@pytest.mark.parametrize("names", [{"cron": HOURLY}, {"cron_expr": HOURLY}, {"cron": HOURLY, "cron_expr": HOURLY}])
def test_company_config_takes_the_hourly_value_when_it_is_given(names):
    assert CompanyConfig(**names).cron == HOURLY


@pytest.mark.parametrize("names", [{"cron": None}, {"cron_expr": None}, {"cron": HOURLY, "cron_expr": EVERY_MINUTE}])
def test_agentos_does_not_start_with_a_cron_nobody_asked_for(tmp_path, names):
    from agno.company.routines import _AUTOMATION_SCHEDULE_ID

    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    with pytest.raises(ValueError):
        AgentOS(db=db, company=CompanyConfig(**names), scheduler=True, telemetry=False)
    assert db.get_schedule(_AUTOMATION_SCHEDULE_ID) is None
    db.close()


def test_company_config_stores_cron_as_its_field():
    import dataclasses

    names = [field.name for field in dataclasses.fields(CompanyConfig)]
    assert "cron" in names and "cron_expr" not in names


def test_company_config_refuses_an_empty_cron():
    with pytest.raises(ValueError, match="cron must be a cron expression"):
        CompanyConfig(cron="")


def test_company_automation_runs_on_the_configured_cron(tmp_path):
    from agno.company.routines import _AUTOMATION_SCHEDULE_ID

    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    os = AgentOS(db=db, company=CompanyConfig(cron=DAILY), scheduler=True, telemetry=False)
    with TestClient(os.get_app()):
        assert db.get_schedule(_AUTOMATION_SCHEDULE_ID)["cron_expr"] == DAILY
    db.close()


def test_declared_routine_is_stored_with_its_cron(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    review = Routine(name="review", executor_type="agent", executor_id="reader", instructions="Review.", cron=DAILY)
    company = CompanyConfig(goals=[Goal(name="Docs", routines=[review])])
    os = AgentOS(db=db, agents=[Agent(id="reader", telemetry=False)], company=company, telemetry=False)
    with TestClient(os.get_app()) as client:
        routines = client.get("/company/routines").json()["data"]
    assert [(row["routine_name"], row["cron"]) for row in routines] == [("review", DAILY)]
    db.close()


def test_yaml_routine_takes_cron(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    config = tmp_path / "config.yaml"
    config.write_text(
        "company:\n  goals:\n    - name: Docs\n      routines:\n        - name: review\n"
        "          executor_type: agent\n          executor_id: reader\n"
        '          instructions: Review the docs.\n          cron: "0 9 * * *"\n'
    )
    os = AgentOS(db=db, agents=[Agent(id="reader", telemetry=False)], config=str(config), telemetry=False)
    with TestClient(os.get_app()) as client:
        routines = client.get("/company/routines").json()["data"]
    assert [row["cron"] for row in routines] == [DAILY]
    db.close()


# -- Python: the Schedule object --


@pytest.mark.parametrize("names", ONE_VALUE)
def test_schedule_takes_either_name(names):
    schedule = Schedule(id="nightly", name="nightly", endpoint="/agents/reader/runs", **names)
    assert schedule.cron == DAILY
    assert schedule.cron_expr == DAILY


def test_schedule_refuses_two_different_values():
    with pytest.raises(ValueError, match=DIFFER):
        Schedule(id="nightly", name="nightly", endpoint="/agents/reader/runs", cron=DAILY, cron_expr=NIGHTLY)


def test_schedule_cron_expr_reads_and_writes_cron():
    schedule = Schedule("nightly", "nightly", NIGHTLY, "/agents/reader/runs")
    assert schedule.cron == NIGHTLY
    schedule.cron_expr = DAILY
    assert schedule.cron == DAILY


def test_schedule_row_keeps_the_stored_column_name():
    schedule = Schedule(id="nightly", name="nightly", endpoint="/agents/reader/runs", cron=DAILY)
    row = schedule.to_dict()
    # The row is what the database adapter inserts, so it holds the column name only.
    assert row["cron_expr"] == DAILY and "cron" not in row
    assert Schedule.from_dict(row).cron == DAILY
    assert Schedule.from_dict({**row, "cron": DAILY}).cron == DAILY


def test_schedule_manager_returns_cron(tmp_path):
    manager = ScheduleManager(SqliteDb(db_file=str(tmp_path / "schedules.db")))
    created = manager.create(name="nightly", cron=NIGHTLY, endpoint="/agents/reader/runs")
    assert created.cron == NIGHTLY
    assert manager.get(created.id).cron == NIGHTLY
    assert [schedule.cron for schedule in manager.list()] == [NIGHTLY]


# -- Python: ScheduleManager.update --


@pytest.mark.parametrize("names", ONE_VALUE)
def test_schedule_manager_update_takes_either_name(tmp_path, names):
    manager = ScheduleManager(SqliteDb(db_file=str(tmp_path / "schedules.db")))
    schedule = manager.create(name="nightly", cron=NIGHTLY, endpoint="/agents/reader/runs")
    updated = manager.update(schedule.id, **names)
    assert updated is not None and updated.cron == DAILY
    assert updated.next_run_at != schedule.next_run_at


def test_schedule_manager_update_refuses_two_different_values(tmp_path):
    manager = ScheduleManager(SqliteDb(db_file=str(tmp_path / "schedules.db")))
    schedule = manager.create(name="nightly", cron=NIGHTLY, endpoint="/agents/reader/runs")
    with pytest.raises(ValueError, match=DIFFER):
        manager.update(schedule.id, cron=DAILY, cron_expr="0 3 * * *")
    assert manager.get(schedule.id).cron == NIGHTLY


@pytest.mark.asyncio
@pytest.mark.parametrize("names", ONE_VALUE)
async def test_schedule_manager_aupdate_takes_either_name(tmp_path, names):
    manager = ScheduleManager(AsyncSqliteDb(db_file=str(tmp_path / "schedules.db")))
    schedule = await manager.acreate(name="nightly", cron=NIGHTLY, endpoint="/agents/reader/runs")
    updated = await manager.aupdate(schedule.id, **names)
    assert updated is not None and updated.cron == DAILY


@pytest.mark.asyncio
async def test_schedule_manager_aupdate_refuses_two_different_values(tmp_path):
    manager = ScheduleManager(AsyncSqliteDb(db_file=str(tmp_path / "schedules.db")))
    schedule = await manager.acreate(name="nightly", cron=NIGHTLY, endpoint="/agents/reader/runs")
    with pytest.raises(ValueError, match=DIFFER):
        await manager.aupdate(schedule.id, cron=DAILY, cron_expr="0 3 * * *")
    assert (await manager.aget(schedule.id)).cron == NIGHTLY


# -- Tools: the Routine arguments of the Company tools --


def _routine_tool(tmp_path, name, use_async):
    db = SqliteDb(db_file=str(tmp_path / "routine.db"))
    tools = CompanyTools(db, registry=Registry(agents=[Agent(id="reviewer", telemetry=False)]))
    function = (tools.get_async_functions() if use_async else tools.functions)[name]
    function.process_entrypoint(strict=True)
    return db, function


async def _call(function, **arguments):
    context = RunContext(run_id="human", session_id="session", user_id="alice")
    result = function.entrypoint(**arguments, _agno_run_context=context)
    return json.loads(await result if inspect.isawaitable(result) else result)


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("names", ONE_VALUE + [{"cron": DAILY, "cron_expr": None}, {"cron": DAILY, "cron_expr": ""}])
async def test_create_goal_routine_takes_either_name(tmp_path, use_async, names):
    db, function = _routine_tool(tmp_path, "create_goal_routine", use_async)
    goal = CompanyManager(db).create(name="SDK", user_id="alice")
    try:
        row = await _call(
            function,
            goal_id=goal["id"],
            name="review",
            executor_type="agent",
            executor_id="reviewer",
            instructions="Review.",
            **names,
        )
        assert db.get_schedule(row["id"])["cron_expr"] == DAILY
        # The result the model reads names the value cron.
        assert row["cron"] == DAILY and "cron_expr" not in row
    finally:
        db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_create_goal_routine_refuses_two_different_values(tmp_path, use_async):
    db, function = _routine_tool(tmp_path, "create_goal_routine", use_async)
    goal = CompanyManager(db).create(name="SDK", user_id="alice")
    try:
        with pytest.raises(ValidationError, match=DIFFER):
            await _call(
                function,
                goal_id=goal["id"],
                name="review",
                executor_type="agent",
                executor_id="reviewer",
                instructions="Review.",
                cron=DAILY,
                cron_expr=NIGHTLY,
            )
        assert db.get_schedules()[1] == 0
    finally:
        db.close()


@pytest.mark.parametrize("use_async", [False, True])
def test_create_goal_routine_offers_only_cron_to_the_model(tmp_path, use_async):
    db, function = _routine_tool(tmp_path, "create_goal_routine", use_async)
    properties = function.parameters["properties"]
    assert "Cron expression" in properties["cron"]["description"]
    assert "cron_expr" not in json.dumps(function.parameters)
    db.close()


@pytest.mark.parametrize("use_async", [False, True])
def test_create_company_goal_offers_only_cron_to_the_model(tmp_path, use_async):
    db, function = _routine_tool(tmp_path, "create_company_goal", use_async)
    schema = json.dumps(function.parameters)
    assert '"cron"' in schema and "cron_expr" not in schema
    db.close()


def test_schedule_list_tool_names_cron():
    from agno.tools.agentos import _format_schedules

    row = Schedule(id="nightly", name="nightly", endpoint="/agents/reader/runs", cron=DAILY).to_dict()
    listed = json.loads(_format_schedules([row], 1, {}))["schedules"][0]
    assert listed["cron"] == DAILY and "cron_expr" not in listed


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("names", ONE_VALUE)
async def test_create_company_goal_takes_either_name_in_a_routine(tmp_path, use_async, names):
    db, function = _routine_tool(tmp_path, "create_company_goal", use_async)
    try:
        routine = dict(name="review", executor_type="agent", executor_id="reviewer", instructions="Review.", **names)
        await _call(function, name="SDK", routines=[routine])
        rows, _ = db.get_schedules()
        assert [row["cron_expr"] for row in rows] == [DAILY]
    finally:
        db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_create_company_goal_refuses_two_different_values_in_a_routine(tmp_path, use_async):
    db, function = _routine_tool(tmp_path, "create_company_goal", use_async)
    try:
        routine = dict(
            name="review",
            executor_type="agent",
            executor_id="reviewer",
            instructions="Review.",
            cron=DAILY,
            cron_expr=NIGHTLY,
        )
        with pytest.raises(ValidationError, match=DIFFER):
            await _call(function, name="SDK", routines=[routine])
        assert db.get_schedules()[1] == 0
    finally:
        db.close()


# -- HTTP: /schedules --


@pytest.mark.parametrize("names", ONE_VALUE + [{"cron": DAILY, "cron_expr": ""}])
def test_schedule_create_takes_either_name(system, names):
    client, _, db = system
    response = client.post("/schedules", json=_schedule_body(**names))
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["cron"] == DAILY
    assert row["cron_expr"] == DAILY
    assert db.get_schedule(row["id"])["cron_expr"] == DAILY
    assert row["next_run_at"] is not None


def test_schedule_create_refuses_two_different_values(system):
    client, _, db = system
    response = client.post("/schedules", json=_schedule_body(cron=DAILY, cron_expr=NIGHTLY))
    assert response.status_code == 422, response.text
    assert DIFFER in response.text
    assert db.get_schedule_by_name("nightly") is None


def test_schedule_create_checks_the_expression_under_the_new_name(system):
    client, _, _ = system
    response = client.post("/schedules", json=_schedule_body(cron="every morning"))
    assert response.status_code == 422, response.text
    assert "Invalid cron expression: every morning" in response.text


@pytest.mark.parametrize("names", ONE_VALUE)
def test_schedule_update_takes_either_name(system, names):
    client, _, db = system
    created = client.post("/schedules", json=_schedule_body(cron=NIGHTLY)).json()
    response = client.patch("/schedules/" + created["id"], json=names)
    assert response.status_code == 200, response.text
    assert response.json()["cron"] == DAILY
    assert response.json()["cron_expr"] == DAILY
    assert db.get_schedule(created["id"])["cron_expr"] == DAILY
    assert response.json()["next_run_at"] != created["next_run_at"]


@pytest.mark.parametrize(
    "body, message",
    [({"cron": DAILY, "cron_expr": "0 3 * * *"}, DIFFER), ({"cron": None}, "'cron' cannot be set to null")],
)
def test_schedule_update_refuses(system, body, message):
    client, _, db = system
    created = client.post("/schedules", json=_schedule_body(cron=NIGHTLY)).json()
    response = client.patch("/schedules/" + created["id"], json=body)
    assert response.status_code == 422, response.text
    assert message in response.text
    assert db.get_schedule(created["id"])["cron_expr"] == NIGHTLY


def test_schedule_update_with_an_empty_cron_makes_it_on_demand(system):
    client, _, db = system
    created = client.post("/schedules", json=_schedule_body(cron=NIGHTLY)).json()
    response = client.patch("/schedules/" + created["id"], json={"cron": ""})
    assert response.status_code == 200, response.text
    assert response.json()["cron"] is None
    assert response.json()["cron_expr"] is None
    assert db.get_schedule(created["id"])["cron_expr"] == ""


def test_schedule_reads_carry_both_names(system):
    client, _, _ = system
    created = client.post("/schedules", json=_schedule_body(cron_expr=DAILY)).json()
    read = client.get("/schedules/" + created["id"]).json()
    listed = next(row for row in client.get("/schedules").json()["data"] if row["id"] == created["id"])
    for row in (read, listed):
        assert row["cron"] == DAILY
        assert row["cron_expr"] == DAILY


# -- HTTP: /company/routines and /company/setup --


@pytest.mark.parametrize("names", ONE_VALUE + [{"cron": DAILY, "cron_expr": None}])
def test_routine_create_takes_either_name(system, names):
    client, _, db = system
    response = client.post("/company/routines", json=_routine_body(client, **names))
    assert response.status_code == 201, response.text
    row = response.json()
    assert row["cron"] == DAILY
    assert row["cron_expr"] == DAILY
    assert row["schedule_type"] == "scheduled"
    assert db.get_schedule(row["id"])["cron_expr"] == DAILY


def test_routine_create_refuses_two_different_values(system):
    client, _, _ = system
    response = client.post("/company/routines", json=_routine_body(client, cron=DAILY, cron_expr=NIGHTLY))
    assert response.status_code == 422, response.text
    assert DIFFER in response.text
    assert client.get("/company/routines").json()["data"] == []


@pytest.mark.parametrize("names", ONE_VALUE)
def test_routine_update_takes_either_name(system, names):
    client, _, db = system
    created = client.post("/company/routines", json=_routine_body(client, cron=NIGHTLY)).json()
    response = client.patch("/company/routines/" + created["id"], json=names)
    assert response.status_code == 200, response.text
    assert response.json()["cron"] == DAILY
    assert response.json()["cron_expr"] == DAILY
    assert db.get_schedule(created["id"])["cron_expr"] == DAILY


@pytest.mark.parametrize("names", [{"cron": None}, {"cron_expr": None}, {"cron": None, "cron_expr": None}])
def test_routine_update_with_a_null_cron_makes_it_on_demand(system, names):
    client, _, db = system
    created = client.post("/company/routines", json=_routine_body(client, cron=NIGHTLY)).json()
    response = client.patch("/company/routines/" + created["id"], json=names)
    assert response.status_code == 200, response.text
    assert response.json()["schedule_type"] == "on_demand"
    assert response.json()["cron"] is None
    assert response.json()["cron_expr"] is None
    assert db.get_schedule(created["id"])["cron_expr"] == ""


@pytest.mark.parametrize("body", [{"cron": DAILY, "cron_expr": "0 3 * * *"}, {"cron": DAILY, "cron_expr": None}])
def test_routine_update_refuses_two_different_values(system, body):
    client, _, db = system
    created = client.post("/company/routines", json=_routine_body(client, cron=NIGHTLY)).json()
    response = client.patch("/company/routines/" + created["id"], json=body)
    assert response.status_code == 422, response.text
    assert DIFFER in response.text
    assert db.get_schedule(created["id"])["cron_expr"] == NIGHTLY


def test_routine_update_refuses_an_empty_cron(system):
    client, _, db = system
    created = client.post("/company/routines", json=_routine_body(client, cron=NIGHTLY)).json()
    response = client.patch("/company/routines/" + created["id"], json={"cron": ""})
    assert response.status_code == 422, response.text
    assert db.get_schedule(created["id"])["cron_expr"] == NIGHTLY


def test_routine_reads_carry_both_names(system):
    client, _, _ = system
    created = client.post("/company/routines", json=_routine_body(client, cron_expr=DAILY)).json()
    read = client.get("/company/routines/" + created["id"]).json()
    listed = client.get("/company/routines").json()["data"][0]
    for row in (read, listed):
        assert row["cron"] == DAILY
        assert row["cron_expr"] == DAILY


@pytest.mark.parametrize("names", ONE_VALUE)
def test_setup_takes_either_name_in_a_routine(system, names):
    client, _, _ = system
    routine = dict(name="review", executor_type="agent", executor_id="reader", instructions="Review the docs.", **names)
    response = client.post("/company/setup", json={"name": "Docs", "routines": [routine]})
    assert response.status_code == 201, response.text
    assert [row["cron"] for row in client.get("/company/routines").json()["data"]] == [DAILY]


def test_setup_refuses_two_different_values_in_a_routine(system):
    client, _, _ = system
    routine = dict(
        name="review",
        executor_type="agent",
        executor_id="reader",
        instructions="Review the docs.",
        cron=DAILY,
        cron_expr=NIGHTLY,
    )
    response = client.post("/company/setup", json={"name": "Docs", "routines": [routine]})
    assert response.status_code == 422, response.text
    assert DIFFER in response.text
    assert client.get("/company/goals").json()["data"] == []


def test_openapi_names_cron_on_requests_and_responses(system):
    client, _, _ = system
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    # A request is documented with cron only; cron_expr is still read.
    for name in ("ScheduleCreate", "ScheduleUpdate", "RoutineCreate", "RoutineUpdate"):
        assert "cron" in schemas[name]["properties"], name
        assert "cron_expr" not in schemas[name]["properties"], name
    # A response carries both until its readers move to cron.
    for name in ("ScheduleResponse", "RoutineResponse"):
        assert {"cron", "cron_expr"} <= set(schemas[name]["properties"]), name


# -- A declaration written for 3.3.0 and the same one written with cron --

YEARLY = "0 9 1 1 *"
NEW_YORK = "America/New_York"


def _declared(tmp_path, folder, **names):
    """Start an AgentOS with one declared Routine and return its stored row and the two API reads of it."""
    (tmp_path / folder).mkdir()
    db = SqliteDb(db_file=str(tmp_path / folder / "company.db"))
    review = Routine(
        name="review", executor_type="agent", executor_id="reader", instructions="Review.", timezone=NEW_YORK, **names
    )
    company = CompanyConfig(goals=[Goal(id="docs", name="Docs", routines=[review])])
    os = AgentOS(db=db, agents=[Agent(id="reader", telemetry=False)], company=company, telemetry=False)
    with TestClient(os.get_app()) as client:
        routine = client.get("/company/routines").json()["data"][0]
        schedule = client.get("/schedules/" + routine["id"]).json()
        stored = db.get_schedule(routine["id"])
    db.close()
    return stored, routine, schedule


def test_a_declaration_under_either_name_stores_the_same_schedule(tmp_path):
    earlier, earlier_routine, earlier_schedule = _declared(tmp_path, "earlier", cron_expr=YEARLY)
    stored, routine, schedule = _declared(tmp_path, "now", cron=YEARLY)
    for key in ("cron_expr", "timezone", "next_run_at", "enabled"):
        assert stored[key] == earlier[key], key
    assert (stored["cron_expr"], stored["timezone"]) == (YEARLY, NEW_YORK)
    assert stored["next_run_at"] is not None
    assert "cron" not in stored
    # A client written against 3.3.0 reads cron_expr, and reads the same from both.
    for now, before in ((routine, earlier_routine), (schedule, earlier_schedule)):
        for key in ("cron_expr", "timezone", "next_run_at"):
            assert now[key] == before[key] == stored[key], key
        assert now["cron"] == YEARLY


def test_a_declaration_without_a_cron_is_on_demand_under_either_name(tmp_path):
    stored, routine, schedule = _declared(tmp_path, "on-demand")
    assert stored["next_run_at"] is None
    assert routine["schedule_type"] == "on_demand"
    assert routine["cron"] is None and routine["cron_expr"] is None
    assert schedule["cron"] is None and schedule["cron_expr"] is None


# -- What Super Agent is given --


def test_super_agent_is_given_cron_and_never_the_earlier_name(tmp_path):
    from agno.os import OSManager
    from agno.tools.toolkit import Toolkit
    from tests.unit.os.test_built_in_wildcards import _FixtureModel

    db = SqliteDb(db_file=str(tmp_path / "os.db"))
    manager = OSManager(model=_FixtureModel(), access_docs=False)
    os = AgentOS(db=db, manager=manager, company=CompanyConfig(), scheduler=True, telemetry=False)
    os.get_app()
    assert os.manager is not None
    schemas = {}
    for owner in [os.manager, *os.manager.members]:
        for toolkit in owner.tools or []:
            if not isinstance(toolkit, Toolkit):
                continue
            for functions in (toolkit.functions, toolkit.get_async_functions()):
                for name, function in functions.items():
                    function.process_entrypoint(strict=False)
                    schemas[(type(toolkit).__name__, name)] = json.dumps(function.to_dict())
    assert not [key for key, schema in schemas.items() if "cron_expr" in schema]
    takes_cron = {key for key, schema in schemas.items() if '"cron"' in schema}
    assert {("CompanyTools", "create_goal_routine"), ("CompanyTools", "create_company_goal")} <= takes_cron
    db.close()


# -- A Routine changed after it is built --


def _review(**names):
    return Routine(name="review", executor_type="agent", executor_id="reader", instructions="Review.", **names)


def test_routine_takes_a_later_write_under_either_name():
    routine = _review(cron_expr=DAILY)
    routine.cron_expr = NIGHTLY
    assert routine.cron == routine.cron_expr == NIGHTLY
    routine.cron = DAILY
    assert routine.cron == routine.cron_expr == DAILY
    # The changed Routine is still one a Goal accepts.
    assert Goal(name="Docs", routines=[routine]).routines[0].cron == DAILY


@pytest.mark.parametrize("names", ONE_VALUE)
def test_routine_copy_takes_either_name(names):
    copy = _review(cron=NIGHTLY).model_copy(update=names)
    assert copy.cron == copy.cron_expr == DAILY


def test_routine_copy_refuses_two_different_values():
    with pytest.raises(ValueError, match=DIFFER):
        _review(cron=DAILY).model_copy(update={"cron": DAILY, "cron_expr": NIGHTLY})


def test_routine_copy_with_a_null_cron_is_on_demand():
    assert _review(cron=DAILY).model_copy(update={"cron_expr": None}).cron is None


def test_routine_holds_its_cron_once():
    assert [key for key in _review(cron_expr=DAILY).model_dump() if "cron" in key] == ["cron"]
    assert [key for key in Routine.model_json_schema()["properties"] if "cron" in key] == ["cron"]


def test_a_routine_written_after_it_is_built_is_stored_with_the_new_cron(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    review = _review(cron_expr=DAILY)
    review.cron_expr = NIGHTLY
    company = CompanyConfig(goals=[Goal(name="Docs", routines=[review])])
    os = AgentOS(db=db, agents=[Agent(id="reader", telemetry=False)], company=company, telemetry=False)
    with TestClient(os.get_app()) as client:
        routine = client.get("/company/routines").json()["data"][0]
    assert routine["cron"] == routine["cron_expr"] == NIGHTLY
    assert db.get_schedule(routine["id"])["cron_expr"] == NIGHTLY
    db.close()


# -- The other ways a tool reaches a model --


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("strict", [False, True])
def test_a_tool_method_given_on_its_own_offers_only_cron(tmp_path, use_async, strict):
    from agno.tools.function import Function

    db = SqliteDb(db_file=str(tmp_path / "routine.db"))
    tools = CompanyTools(db)
    method = tools.acreate_goal_routine if use_async else tools.create_goal_routine
    function = Function.from_callable(method, strict=strict)
    function.process_entrypoint(strict=strict)
    schema = json.dumps(function.to_dict())
    assert '"cron"' in schema and "cron_expr" not in schema
    db.close()


def test_a_tool_call_that_still_sends_the_earlier_name_runs(tmp_path):
    from agno.tools.function import Function, FunctionCall

    db = SqliteDb(db_file=str(tmp_path / "routine.db"))
    tools = CompanyTools(db, registry=Registry(agents=[Agent(id="reviewer", telemetry=False)]))
    goal = CompanyManager(db).create(name="SDK", user_id="alice")
    given = {
        "method": Function.from_callable(tools.create_goal_routine),
        "toolkit": tools.functions["create_goal_routine"],
    }
    for name, function in given.items():
        function.process_entrypoint(strict=False)
        function._run_context = RunContext(run_id="human", session_id="session", user_id="alice")
        routine = dict(name=name, executor_type="agent", executor_id="reviewer", instructions="Review.")
        call = FunctionCall(function=function, arguments={"goal_id": goal["id"], **routine, "cron_expr": DAILY})
        assert call.execute().status == "success", call.error
        assert db.get_schedule(json.loads(call.result)["id"])["cron_expr"] == DAILY
    db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("given", ["toolkit", "function", "method"])
async def test_a_company_tool_published_over_mcp_lists_only_cron_and_takes_either_name(tmp_path, given):
    pytest.importorskip("fastmcp")
    from fastmcp import Client

    from agno.os import MCPConfig
    from agno.os.mcp import build_mcp_server

    db = SqliteDb(db_file=str(tmp_path / "routine.db"))
    registry = Registry(agents=[Agent(id="reviewer", telemetry=False)])
    tools = CompanyTools(db, include_tools=["create_goal_routine"], registry=registry)
    tool = {"toolkit": tools, "function": tools.functions["create_goal_routine"], "method": tools.create_goal_routine}
    os = AgentOS(agents=[Agent(id="reader", telemetry=False)], mcp=MCPConfig(tools=[tool[given]], default_tools=False))
    goal = CompanyManager(db).create(name="SDK")
    routine = dict(goal_id=goal["id"], executor_type="agent", executor_id="reviewer", instructions="Review.")
    async with Client(build_mcp_server(os)) as client:
        (published,) = await client.list_tools()
        schema = json.dumps(published.model_dump(mode="json"))
        assert '"cron"' in schema and "cron_expr" not in schema
        # A caller written against 3.3.0 still sends cron_expr.
        await client.call_tool(published.name, {**routine, "name": "now", "cron": DAILY})
        await client.call_tool(published.name, {**routine, "name": "earlier", "cron_expr": NIGHTLY})
    stored = {row["name"].split(".")[-1]: row["cron_expr"] for row in db.get_schedules()[0]}
    assert stored == {"now": DAILY, "earlier": NIGHTLY}
    db.close()


# -- What is not a Routine keeps its own keys --


@pytest.mark.asyncio
@pytest.mark.parametrize("use_async", [False, True])
async def test_company_tools_leave_a_goals_own_metadata_as_it_is(tmp_path, use_async):
    db, function = _routine_tool(tmp_path, "get_company_goal", use_async)
    metadata = {"cron": "mine", "cron_expr": "also mine", "notes": {"cron_expr": "nested"}}
    goal = CompanyManager(db).create(name="SDK", user_id="alice", metadata=metadata)
    try:
        read = await _call(function, goal_id=goal["id"])
        assert {key: read["metadata"][key] for key in metadata} == metadata
    finally:
        db.close()


# -- Only null and the empty string count as not given --


@pytest.mark.parametrize(
    "names",
    [{"cron": None, "cron_expr": False}, {"cron": False, "cron_expr": DAILY}, {"cron_expr": False}, {"cron": 0}],
)
def test_routine_create_checks_a_value_that_is_not_text(system, names):
    client, _, _ = system
    response = client.post("/company/routines", json=_routine_body(client, **names))
    assert response.status_code == 422, response.text
    assert client.get("/company/routines").json()["data"] == []


@pytest.mark.parametrize("names", [{"cron": "", "cron_expr": DAILY}, {"cron": DAILY, "cron_expr": ""}])
def test_routine_create_takes_an_empty_value_as_not_given(system, names):
    client, _, _ = system
    response = client.post("/company/routines", json=_routine_body(client, **names))
    assert response.status_code == 201, response.text
    assert response.json()["cron"] == DAILY


# -- What a type checker is shown --


def test_routine_typing_constructor_lists_every_field_and_the_earlier_name():
    import ast

    from agno.company import declarations

    source = ast.parse(inspect.getsource(declarations.Routine))
    constructor = next(
        node for node in ast.walk(source) if isinstance(node, ast.FunctionDef) and node.name == "__init__"
    )
    assert [argument.arg for argument in constructor.args.kwonlyargs] == [*Routine.model_fields, "cron_expr"]
    # The constructor exists for type checkers only.
    assert "__init__" not in vars(Routine)
