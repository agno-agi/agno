"""is_component, current_version and stage on the agent, team and workflow read routes.

A stored agent, team or workflow is a component wherever it is read: on its own detail route, in a
listing, as a team member and as a workflow step. One written in code is not.
"""

from typing import Any, Dict, Optional

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.agent.agent import get_agent_by_id
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.schema import stored_component_fields
from agno.registry import Registry
from agno.team import Team

STORED = {"is_component": True, "current_version": 1, "stage": "published"}
CODE = {"is_component": False, "current_version": None, "stage": None}


def flags(response: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    # The routes leave out a field that is None.
    response = response or {}
    return {
        "is_component": response.get("is_component", False),
        "current_version": response.get("current_version"),
        "stage": response.get("stage"),
    }


def by_id(entries: Any) -> Dict[str, Dict[str, Any]]:
    return {entry["id"]: entry for entry in entries or []}


@pytest.fixture
def db(tmp_path) -> SqliteDb:
    return SqliteDb(id="components-db", db_file=str(tmp_path / "components.db"))


@pytest.fixture
def client(db) -> TestClient:
    Agent(id="stored-agent", name="Stored Agent", db=db).save()
    agent_os = AgentOS(
        id="test-os",
        db=db,
        registry=Registry(dbs=[db]),
        agents=[Agent(id="code-agent", name="Code Agent")],
        teams=[Team(id="code-team", name="Code Team", members=[Agent(id="code-member", name="Code Member")])],
        telemetry=False,
    )
    client = TestClient(agent_os.get_app(), raise_server_exceptions=False)

    stored_member = {"type": "agent", "agent_id": "stored-agent"}
    code_member = {"type": "agent", "agent_id": "code-agent"}
    components = [
        ("stored-team", "team", {"members": [stored_member, code_member]}),
        ("outer-team", "team", {"members": [{"type": "team", "team_id": "stored-team"}]}),
        (
            "stored-workflow",
            "workflow",
            {
                "steps": [
                    {"type": "Step", "name": "agent", "step_id": "agent", "agent_id": "stored-agent"},
                    {"type": "Step", "name": "team", "step_id": "team", "team_id": "stored-team"},
                    {"type": "Step", "name": "code", "step_id": "code", "agent_id": "code-agent"},
                ]
            },
        ),
    ]
    for component_id, component_type, config in components:
        created = client.post(
            "/components",
            json={
                "name": component_id,
                "component_id": component_id,
                "component_type": component_type,
                "stage": "published",
                "config": {"id": component_id, "name": component_id, **config},
            },
        )
        assert created.status_code == 201, created.text
    return client


def test_agent_detail_marks_a_stored_agent(client):
    stored = client.get("/agents/stored-agent")
    code = client.get("/agents/code-agent")

    assert stored.status_code == 200, stored.text
    assert flags(stored.json()) == STORED
    assert code.status_code == 200, code.text
    assert flags(code.json()) == CODE


def test_team_detail_marks_a_stored_team_and_its_stored_members(client):
    stored = client.get("/teams/stored-team")
    code = client.get("/teams/code-team")

    assert stored.status_code == 200, stored.text
    assert flags(stored.json()) == STORED
    members = by_id(stored.json()["members"])
    assert flags(members["stored-agent"]) == STORED
    assert flags(members["code-agent"]) == CODE

    assert code.status_code == 200, code.text
    assert flags(code.json()) == CODE
    assert flags(by_id(code.json()["members"])["code-member"]) == CODE


def test_team_detail_marks_a_stored_team_nested_in_a_team(client):
    response = client.get("/teams/outer-team")

    assert response.status_code == 200, response.text
    nested = by_id(response.json()["members"])["stored-team"]
    assert flags(nested) == STORED
    assert flags(by_id(nested["members"])["stored-agent"]) == STORED


def test_team_listing_marks_stored_members(client):
    response = client.get("/teams")

    assert response.status_code == 200, response.text
    teams = by_id(response.json())
    assert flags(teams["code-team"]) == CODE
    assert flags(teams["stored-team"]) == STORED
    members = by_id(teams["stored-team"]["members"])
    assert flags(members["stored-agent"]) == STORED
    assert flags(members["code-agent"]) == CODE


def test_workflow_detail_marks_a_stored_workflow_and_its_stored_steps(client):
    response = client.get("/workflows/stored-workflow")

    assert response.status_code == 200, response.text
    assert flags(response.json()) == STORED
    steps = {step["name"]: step for step in response.json()["steps"]}
    assert flags(steps["agent"]["agent"]) == STORED
    assert flags(steps["team"]["team"]) == STORED
    assert flags(by_id(steps["team"]["team"]["members"])["stored-agent"]) == STORED
    assert flags(steps["code"]["agent"]) == CODE


def test_workflow_detail_agrees_with_the_listing(client):
    listed = by_id(client.get("/workflows").json())["stored-workflow"]
    detail = client.get("/workflows/stored-workflow").json()

    assert flags(detail) == flags(listed) == STORED


def test_a_draft_only_agent_is_a_component(client, db):
    Agent(id="draft-agent", name="Draft Agent", db=db).save(stage="draft")

    response = client.get("/agents/draft-agent")

    assert response.status_code == 200, response.text
    assert response.json()["is_component"] is True
    assert response.json()["stage"] == "draft"


def test_a_stored_agent_served_from_code_reports_no_version_or_stage(db):
    Agent(id="stored-agent", name="Stored Agent", db=db).save()
    loaded = get_agent_by_id(db=db, id="stored-agent")
    assert loaded is not None and loaded._version == 1
    agent_os = AgentOS(id="test-os", db=db, registry=Registry(dbs=[db]), agents=[loaded], telemetry=False)
    client = TestClient(agent_os.get_app(), raise_server_exceptions=False)

    response = client.get("/agents")

    assert response.status_code == 200, response.text
    assert flags(by_id(response.json())["stored-agent"]) == CODE


def test_stored_component_fields_reads_the_stamp_unless_told():
    stamped = Agent(id="a")
    stamped._version, stamped._stage = 3, "published"

    assert stored_component_fields(stamped) == {"is_component": True, "current_version": 3, "stage": "published"}
    assert stored_component_fields(stamped, is_component=False) == CODE
    assert stored_component_fields(Agent(id="b")) == CODE
