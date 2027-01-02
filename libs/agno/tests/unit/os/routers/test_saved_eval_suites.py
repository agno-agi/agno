"""Saved suites are data. They run only against an explicitly authorized target."""

from time import time
from unittest.mock import patch

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.client.os import AgentOSClient
from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.models.response import ToolExecution
from agno.os import AgentOS, Authorization
from agno.os.routers.evals.schemas import SavedEvalSuiteDefinition
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.team import Team

URL = "/saved-eval-suites"
SECRET = "test-secret-for-saved-eval-suites"
DEFINITION = {
    "name": "Order lookup",
    "cases": [
        {
            "name": "lookup",
            "input": "Where is my order?",
            "expected_tool_calls": ["lookup"],
            "conversation": "order",
            "sources": ["orders.md"],
        },
        {
            "name": "follow-up",
            "input": "When will it arrive?",
            "expected_tool_calls": ["lookup"],
            "conversation": "order",
        },
        {"name": "control", "input": "Track my parcel", "expected_tool_calls": ["track"]},
    ],
}
TARGET = {"agent_id": "assistant", "revision": 1}


def _headers(user="alice", scopes=None):
    if scopes is None:
        scopes = ["evals:read", "evals:write", "evals:delete", "agents:assistant:run", "teams:helpers:run"]
    token = jwt.encode(
        {"sub": user, "aud": "saved-evals", "scopes": scopes, "exp": int(time()) + 600}, SECRET, algorithm="HS256"
    )
    return {"Authorization": f"Bearer {token}"}


def _app(db):
    agent = Agent(id="assistant", db=db)
    return AgentOS(
        id="saved-evals",
        db=db,
        agents=[agent],
        teams=[Team(id="helpers", members=[agent], db=db)],
        telemetry=False,
        authorization=Authorization(verification_keys=[SECRET], algorithm="HS256", audience="saved-evals"),
        user_isolation=True,
    ).get_app()


@pytest.fixture
def client(tmp_path):
    return TestClient(_app(SqliteDb(db_file=str(tmp_path / "db.sqlite"))), headers=_headers())


def _create(client):
    resp = client.post(URL, json=DEFINITION)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["user_id"] == "alice" and data["revision"] == 1
    assert "agent_id" not in data["cases"][0]
    return f"{URL}/{data['id']}"


async def _tool_run(target, *args, **kwargs):
    output = TeamRunOutput if isinstance(target, Team) else RunOutput
    yield output(
        content="Tomorrow",
        status=RunStatus.completed,
        tools=[ToolExecution(tool_call_id="call", tool_name="lookup", tool_args={})],
    )


def test_revision_snapshot_survives_restart_edit_and_delete(client, tmp_path):
    path = _create(client)
    original = client.get(path).json()
    client = TestClient(_app(SqliteDb(db_file=str(tmp_path / "db.sqlite"))), headers=_headers())
    assert client.get(path).json() == original
    assert client.get("/eval-suites").json() == []
    with patch.object(Agent, "arun", _tool_run), patch.object(Team, "arun", _tool_run):
        run = client.post(path + "/runs", json=TARGET)
        assert run.status_code == 200, run.text
        first = run.json()
        other = client.post(path + "/runs", json={"team_id": "helpers", "revision": 1})
        assert other.status_code == 200, other.text
        second = other.json()
    assert first["agent_id"] == "assistant" and second["team_id"] == "helpers"
    sessions = []
    for result in [first, second]:
        assert result["eval_input"]["suite_id"] == original["id"]
        assert result["eval_input"]["suite_revision"] == 1
        assert result["eval_input"]["suite_definition"] == {
            k: original[k] for k in ("name", "cases", "default_timeout")
        }
        cases = result["eval_data"]["cases"]
        assert [c["passed"] for c in cases] == [True, True, False]
        assert cases[0]["session_id"] == cases[1]["session_id"] != "order"
        sessions.extend([cases[0]["session_id"], cases[2]["session_id"]])
    assert len(set(sessions)) == 4
    assert client.get("/eval-runs", params={"suite_id": original["id"]}).json()["meta"]["total_count"] == 2
    baseline = {"baseline_run_id": first["id"]}
    assert client.get(f"/eval-runs/{second['id']}/comparison", params=baseline).status_code == 200
    revision1 = {"expected_revision": 1}
    edit = client.put(path, json={**DEFINITION, "name": "Updated"}, params=revision1)
    assert edit.json()["revision"] == 2
    assert client.put(path, json=DEFINITION, params=revision1).status_code == 409
    assert client.delete(path, params=revision1).status_code == 409
    assert client.post(path + "/runs", json=TARGET).status_code == 409
    with patch.object(Agent, "arun", _tool_run):
        next_run = client.post(path + "/runs", json={**TARGET, "revision": 2}).json()
    assert client.get(f"/eval-runs/{next_run['id']}/comparison", params=baseline).status_code == 400
    assert client.delete(path, params={"expected_revision": 2}).status_code == 204
    assert client.get(path).status_code == 404
    stored = client.get("/eval-runs/" + first["id"]).json()
    assert stored["eval_input"] == first["eval_input"]


def test_scope_visibility_and_target_permissions(client):
    path = _create(client)
    bob = _headers("bob")
    assert client.get(URL, headers=bob).json()["meta"]["total_count"] == 0
    assert client.get(path, headers=bob).status_code == 404
    assert client.put(path, params={"expected_revision": 1}, headers=bob, json=DEFINITION).status_code == 404
    assert client.delete(path, params={"expected_revision": 1}, headers=bob).status_code == 404
    assert client.post(path + "/runs", headers=bob, json=TARGET).status_code == 404
    read = _headers(scopes=["evals:read"])
    assert client.post(URL, headers=read, json=DEFINITION).status_code == 403
    assert client.put(path, params={"expected_revision": 1}, headers=read, json=DEFINITION).status_code == 403
    assert client.delete(path, params={"expected_revision": 1}, headers=read).status_code == 403
    assert client.get(path, headers=_headers(scopes=["evals:write"])).status_code == 403
    with patch.object(Agent, "arun") as arun:
        for scopes in (
            ["evals:read", "evals:write"],
            ["evals:write", "agents:assistant:run"],
            ["evals:read", "agents:assistant:run"],
        ):
            assert client.post(path + "/runs", headers=_headers(scopes=scopes), json=TARGET).status_code == 403
        arun.assert_not_called()
    assert client.get("/eval-runs").json()["data"] == []


def test_reject_ambiguous_or_privileged_definitions(client):
    case = DEFINITION["cases"][0]
    for cases in ([], [case, case], [{"name": "no checks", "input": "hello"}], [{**case, "criteria": " "}]):
        assert client.post(URL, json={**DEFINITION, "cases": cases}).status_code == 422
    for field in (
        "agent_id",
        "team_id",
        "session_id",
        "user_id",
        "session_state",
        "dependencies",
        "metadata",
        "version",
    ):
        assert client.post(URL, json={"name": "invalid", "cases": [{**case, field: "private"}]}).status_code == 422
    assert client.post(URL, json={**DEFINITION, "user_id": "bob"}).status_code == 422
    path = _create(client)
    for payload in (
        {"revision": 1},
        {"agent_id": "assistant"},
        {**TARGET, "team_id": "helpers"},
        {**TARGET, "cases": [case]},
    ):
        assert client.post(path + "/runs", json=payload).status_code == 422
    posted = {
        "name": "forged",
        "cases": [{"name": "first", "input": "a", "agent_id": "assistant", "criteria": "b"}],
        "_saved_definition": client.get(path).json(),
    }
    assert client.post("/eval-suites", json=posted).status_code == 422


def test_database_without_support_is_explicit():
    client = TestClient(_app(InMemoryDb()), headers=_headers())
    assert client.post(URL, json=DEFINITION).status_code == 501


@pytest.mark.asyncio
@pytest.mark.parametrize("sync", [True, False])
async def test_sdk_lifecycle(tmp_path, sync):
    db = (SqliteDb if sync else AsyncSqliteDb)(id="saved", db_file=str(tmp_path / "sdk.db"))
    app = _app(db)
    client = AgentOSClient(base_url="http://testserver", headers=_headers())
    definition = SavedEvalSuiteDefinition.model_validate(DEFINITION)

    async def call(name, *args, **kwargs):
        method = getattr(client, name + "_sync" if sync else name)
        result = method(*args, db_id="saved", **kwargs)
        return result if sync else await result

    with (
        patch("agno.client.os.get_default_sync_client", return_value=TestClient(app)),
        patch.object(Agent, "arun", _tool_run),
    ):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http:
            with patch("agno.client.os.get_default_async_client", return_value=http):
                suite = await call("create_saved_eval_suite", definition)
                assert await call("get_saved_eval_suite", suite.id) == suite
                page = await call("list_saved_eval_suites", limit=1)
                assert page.data[0].id == suite.id and "cases" not in page.data[0].model_dump()
                run = await call("run_saved_eval_suite", suite.id, **TARGET)
                assert run.eval_input["suite_revision"] == 1
                suite.name = "New name"
                updated = await call("update_saved_eval_suite", suite.id, suite, expected_revision=1)
                assert updated.revision == 2 and updated.name == suite.name
                await call("delete_saved_eval_suite", suite.id, expected_revision=2)
                assert not (await call("list_saved_eval_suites")).data
