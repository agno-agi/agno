"""An interface shares the component catalog with agents, teams and workflows, but it is none of them.

Nothing runs it, and only /interfaces changes it, because that API checks that the caller may run what it serves.
"""

import json

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent, get_agent_by_id
from agno.db.base import ComponentType
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.registry import Registry
from agno.run.base import RunContext
from agno.team import get_team_by_id
from agno.tools.studio import StudioTools
from agno.workflow import get_workflow_by_id

INTERFACE_ID = "slack-1"
CONFIG = {"platform": "slack", "agent_id": "support", "enabled": True}
ALICE = RunContext(run_id="run", session_id="session", user_id="alice")


@pytest.fixture
def db(tmp_path):
    """A published agent, and an interface Alice made for it that has the same name."""
    db = SqliteDb(db_file=str(tmp_path / "components.db"))
    db.create_component_with_config(
        "support", ComponentType.AGENT, name="Support", config={"id": "support", "name": "Support"}, stage="published"
    )
    db.create_component_with_config(
        INTERFACE_ID, ComponentType.INTERFACE, name="Support", config=CONFIG, stage="published", user_id="alice"
    )
    return db


@pytest.fixture
def client(db):
    return TestClient(AgentOS(agents=[Agent(id="in-code", db=db)], db=db, telemetry=False).get_app())


@pytest.fixture
def assert_unchanged(db):
    """Checks after the test that the interface is as it was."""
    before = db.get_component(INTERFACE_ID), db.list_configs(INTERFACE_ID, include_config=True)
    yield
    assert (db.get_component(INTERFACE_ID), db.list_configs(INTERFACE_ID, include_config=True)) == before


@pytest.mark.parametrize("load", [get_agent_by_id, get_team_by_id, get_workflow_by_id])
@pytest.mark.parametrize("options", [{}, {"version": 1}, {"published_only": False}, {"user_id": "alice"}])
def test_it_does_not_load_as_something_to_run(db, load, options):
    assert load(db, INTERFACE_ID, **options) is None


def test_the_agent_it_serves_still_loads(db):
    for options in ({}, {"version": 1}, {"published_only": False}, {"user_id": "bob"}):
        assert get_agent_by_id(db, "support", **options).id == "support"


@pytest.mark.parametrize("kind", ["agents", "teams", "workflows"])
def test_run_routes_do_not_know_it(client, kind):
    assert client.get(f"/{kind}/{INTERFACE_ID}").status_code == 404
    assert client.post(f"/{kind}/{INTERFACE_ID}/runs", data={"message": "hi"}).status_code == 404


def test_components_lists_and_reads_it(client):
    listed = client.get("/components", params={"component_type": "interface"}).json()
    assert [row["component_id"] for row in listed["data"]] == [INTERFACE_ID]
    assert client.get(f"/components/{INTERFACE_ID}").json()["component_type"] == "interface"


@pytest.mark.usefixtures("assert_unchanged")
@pytest.mark.parametrize(
    "method, path, body",
    [
        ("POST", "/components", {"name": "Another", "component_type": "interface", "config": CONFIG}),
        ("PATCH", f"/components/{INTERFACE_ID}", {"name": "Renamed"}),
        ("DELETE", f"/components/{INTERFACE_ID}", None),
        ("POST", f"/components/{INTERFACE_ID}/configs", {"config": {**CONFIG, "agent_id": "in-code"}}),
        ("PATCH", f"/components/{INTERFACE_ID}/configs/1", {"config": {**CONFIG, "agent_id": "in-code"}}),
        ("DELETE", f"/components/{INTERFACE_ID}/configs/1", None),
        ("POST", f"/components/{INTERFACE_ID}/configs/1/set-current", None),
    ],
)
def test_components_does_not_write_it(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 400
    assert "/interfaces" in response.json()["detail"]
    assert client.get("/components", params={"component_type": "interface"}).json()["meta"]["total_count"] == 1


def test_an_agent_cannot_be_turned_into_one(client, db):
    client.patch("/components/support", json={"component_type": "interface"})
    assert db.get_component("support")["component_type"] == "agent"


def test_a_team_cannot_have_it_as_a_member(client, db):
    members = [{"type": "agent", "agent_id": INTERFACE_ID}]
    team = {"name": "Team", "component_type": "team", "config": {"name": "Team", "members": members}}
    response = client.post("/components", json=team)
    assert response.status_code == 400
    assert INTERFACE_ID in response.json()["detail"]


def test_a_workflow_step_does_not_keep_it_from_being_deleted(client, db):
    steps = [{"type": "Step", "name": "answer", "agent_id": INTERFACE_ID}]
    workflow = {"name": "Flow", "component_type": "workflow", "config": {"name": "Flow", "steps": steps}}
    assert client.post("/components", json=workflow).status_code == 201
    assert db.delete_component(INTERFACE_ID, hard_delete=True)


@pytest.mark.parametrize("run_context", [None, ALICE])
class TestStudio:
    @pytest.fixture
    def studio(self, db):
        return StudioTools(registry=Registry(dbs=[db]), db=db)

    def test_it_is_not_listed(self, studio, run_context):
        data = json.loads(studio.list_components(_agno_run_context=run_context))["data"]
        assert [row["id"] for row in data["components"]] == ["support"]
        assert data["db_total"] == 1

    def test_its_name_does_not_get_in_the_way_of_the_agent(self, studio, run_context):
        found = json.loads(studio.get_component("Support", _agno_run_context=run_context))
        assert found["data"]["id"] == "support"

    @pytest.mark.usefixtures("assert_unchanged")
    def test_it_is_not_found(self, studio, run_context):
        for call in (
            lambda: studio.get_component(INTERFACE_ID, _agno_run_context=run_context),
            lambda: studio.list_versions(INTERFACE_ID, _agno_run_context=run_context),
            lambda: studio.edit_agent(INTERFACE_ID, instructions="Hi", _agno_run_context=run_context),
            lambda: studio.publish_component(INTERFACE_ID, _agno_run_context=run_context),
            lambda: studio.set_current_version(INTERFACE_ID, 1, _agno_run_context=run_context),
            lambda: studio.delete_version(INTERFACE_ID, 1, _agno_run_context=run_context),
            lambda: studio.archive_component(INTERFACE_ID, _agno_run_context=run_context),
            lambda: studio.restore_component(INTERFACE_ID, _agno_run_context=run_context),
        ):
            assert json.loads(call())["error"]["code"] == "component_not_found"
