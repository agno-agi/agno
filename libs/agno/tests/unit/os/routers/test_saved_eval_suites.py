"""Saved suites are data. They run only against an explicitly authorized target."""

import asyncio
from copy import deepcopy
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
from agno.eval.comparison import compare_saved
from agno.job_queue import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.models.response import ToolExecution
from agno.os import AgentOS, Authorization
from agno.os.job_queue import QueueWorker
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
    comparison = client.get(f"/eval-runs/{next_run['id']}/comparison", params=baseline).raise_for_status().json()
    assert comparison["summary"]["counts"] == {"unchanged": 3}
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
                run = await call("run_saved_eval_suite", suite.id, **TARGET, case_name="follow-up")
                assert run.eval_input["suite_revision"] == 1
                assert run.eval_input["case_name"] == "follow-up"
                assert [case["name"] for case in run.eval_data["cases"]] == ["lookup", "follow-up"]
                assert run.eval_data["sampled"] and run.eval_data["manifest"]["filtered"] == ["control"]
                suite.name = "New name"
                updated = await call("update_saved_eval_suite", suite.id, suite, expected_revision=1)
                assert updated.revision == 2 and updated.name == suite.name
                await call("delete_saved_eval_suite", suite.id, expected_revision=2)
                assert not (await call("list_saved_eval_suites")).data


def test_comparison_uses_saved_checks_and_conversation_history(client):
    path = _create(client)
    edit = deepcopy(DEFINITION)
    lookup, _, control = edit["cases"]
    lookup.update(sources=["new.md"], tags=["smoke"])
    control["expected_tool_calls"] = ["lookup"]
    edit["cases"].append({**control, "name": "added"})
    with patch.object(Agent, "arun", _tool_run):
        first = client.post(path + "/runs", json=TARGET).raise_for_status().json()
        client.put(path, json=edit, params={"expected_revision": 1}).raise_for_status()
        second = client.post(path + "/runs", json={**TARGET, "revision": 2}).raise_for_status().json()
        lookup["input"] = "Where is order A42?"
        edit["cases"].pop()
        client.put(path, json=edit, params={"expected_revision": 2}).raise_for_status()
        third = client.post(path + "/runs", json={**TARGET, "revision": 3}).raise_for_status().json()

    client.delete(path, params={"expected_revision": 3}).raise_for_status()
    for before, after, expected in (
        (first, second, {"lookup": "unchanged", "follow-up": "unchanged", "control": "changed", "added": "added"}),
        (second, third, {"lookup": "changed", "follow-up": "changed", "control": "unchanged", "added": "removed"}),
    ):
        res = client.get(f"/eval-runs/{after['id']}/comparison", params={"baseline_run_id": before["id"]})
        offline = compare_saved(after["eval_data"], before["eval_data"])
        assert res.raise_for_status().json() == offline.model_dump(mode="json")
        assert {row.name: row.outcome for row in offline.cases} == expected
        assert offline.summary.comparable == list(expected.values()).count("unchanged")
        assert offline.summary.pass_rate_delta == 0


def test_timeout_and_expected_tool_order_do_not_hide_a_regression(client):
    case = {**DEFINITION["cases"][0], "expected_tool_calls": ["lookup", "track"]}
    definition = {"name": "Orders", "cases": [case]}
    path = URL + "/" + client.post(URL, json=definition).raise_for_status().json()["id"]

    async def both_tools(*args, **kwargs):
        async for output in _tool_run(*args, **kwargs):
            output.tools.append(ToolExecution(tool_call_id="second", tool_name="track", tool_args={}))
            yield output

    with patch.object(Agent, "arun", both_tools):
        before = client.post(path + "/runs", json=TARGET).raise_for_status().json()
    case["expected_tool_calls"].reverse()
    definition["default_timeout"] = 180
    client.put(path, json=definition, params={"expected_revision": 1}).raise_for_status()
    with patch.object(Agent, "arun", _tool_run):
        after = client.post(path + "/runs", json={**TARGET, "revision": 2}).raise_for_status().json()
    result = client.get(f"/eval-runs/{after['id']}/comparison", params={"baseline_run_id": before["id"]})
    comparison = compare_saved(after["eval_data"], before["eval_data"])
    assert result.raise_for_status().json() == comparison.model_dump(mode="json")
    assert comparison.summary.counts == {"regressed": 1}
    assert comparison.summary.pass_rate_delta == -1


def test_saved_selection_includes_prior_turns_and_filters_other_cases(client):
    definition = deepcopy(DEFINITION)
    definition["cases"][1]["tags"] = ["smoke"]
    definition["cases"].append({**definition["cases"][0], "name": "later"})
    path = URL + "/" + client.post(URL, json=definition).raise_for_status().json()["id"]
    with patch.object(Agent, "arun", _tool_run):
        full = client.post(path + "/runs", json=TARGET).raise_for_status().json()
        run = client.post(path + "/runs", json={**TARGET, "tag": "smoke"}).raise_for_status().json()
        assert client.post(path + "/runs", json={**TARGET, "tag": "unknown"}).status_code == 400
    cases = run["eval_data"]["cases"]
    assert [case["name"] for case in cases] == ["lookup", "follow-up"]
    assert cases[0]["session_id"] == cases[1]["session_id"]
    assert run["eval_input"]["tag"] == "smoke"
    assert len(run["eval_input"]["suite_definition"]["cases"]) == 4
    diff = compare_saved(run["eval_data"], full["eval_data"])
    assert diff.summary.sampled and diff.summary.counts == {"unchanged": 2}


def test_invalid_tags_and_revisions_are_rejected_before_writes(client):
    path = _create(client)
    edit = deepcopy(DEFINITION)
    for tag in ("", " ", " orders", "orders "):
        edit["cases"][0]["tags"] = ["smoke", tag]
        assert client.post(URL, json=edit).status_code == 422
        assert client.put(path, params={"expected_revision": 1}, json=edit).status_code == 422
    invalid = {"expected_revision": 2**63}
    assert client.put(path, params=invalid, json=DEFINITION).status_code == 422
    assert client.delete(path, params=invalid).status_code == 422
    assert client.get(URL).json()["meta"]["total_count"] == 1
    assert client.get(path).json()["revision"] == 1


@pytest.mark.asyncio
async def test_in_memory_sqlite_keeps_suite_on_event_loop():
    db = SqliteDb(db_url="sqlite:///:memory:")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_app(db)), base_url="http://test", headers=_headers()
    ) as client:
        saved = (await client.post(URL, json=DEFINITION)).raise_for_status().json()
        assert db.get_eval_suite(saved["id"])["revision"] == 1
        path = f"{URL}/{saved['id']}"
        reads = await asyncio.gather(client.get(path), client.get(path))
        assert [r.json() for r in reads] == [saved, saved]
        updated = await client.put(path, params={"expected_revision": 1}, json=DEFINITION)
        assert updated.json()["revision"] == 2
        (await client.delete(path, params={"expected_revision": 2})).raise_for_status()
        assert db.get_eval_suite(saved["id"]) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("durable", [False, True])
@pytest.mark.parametrize("selection", [None, "follow-up"])
async def test_background_run_keeps_accepted_revision_after_delete(tmp_path, durable, selection):
    db = SqliteDb(db_file=str(tmp_path / "background.db"))
    agent = Agent(id="assistant", db=db, telemetry=False)
    server = AgentOS(db=db, agents=[agent], telemetry=False)
    app = server.get_app()
    if durable:
        config = QueueConfig(durable=True)
        worker = QueueWorker(InMemoryQueueStore(), lambda *args: agent, config, authorization_app=app)
        worker._resolve_eval_suite_handles = lambda: (server.dbs, server._agents, server._teams, server._eval_suites)
        app.state.queue_worker = worker

    release = asyncio.Event()
    sessions = []

    async def answer(target, **kwargs):
        await release.wait()
        sessions.append(kwargs["session_id"])
        async for output in _tool_run(target, **kwargs):
            yield output

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        client = AgentOSClient("http://test")
        with patch("agno.client.os.get_default_async_client", return_value=http), patch.object(Agent, "arun", answer):
            saved = await client.create_saved_eval_suite(SavedEvalSuiteDefinition.model_validate(DEFINITION))
            run = await client.run_saved_eval_suite(
                saved.id, **TARGET, case_name=selection, background=True, headers={"Idempotency-Key": "first"}
            )
            assert run.eval_data["summary"]["status"] == "RUNNING"
            assert all("session_id" not in c for c in run.eval_input["cases"])
            if durable:
                retry = await client.run_saved_eval_suite(
                    saved.id, **TARGET, case_name=selection, background=True, headers={"Idempotency-Key": "first"}
                )
                assert retry.id == run.id
            await client.delete_saved_eval_suite(saved.id, expected_revision=1)
            release.set()
            if durable:
                job = await worker.store.claim_job(worker.worker_id, worker.config.lock_grace_seconds)
                await worker._execute_claimed(job)
            for _ in range(200):
                result = await client.get_eval_run(run.id)
                if result.eval_data["summary"]["status"] != "RUNNING":
                    break
                await asyncio.sleep(0.01)
            assert result.eval_data["summary"]["status"] == ("PASS" if selection else "FAIL")
            assert result.eval_input["case_name"] == selection
            assert result.eval_input == run.eval_input
            assert result.eval_data["manifest"] == run.eval_data["manifest"]
            assert result.eval_data["manifest"]["suite_revision"] == 1
            assert len(sessions) == (2 if selection else 3)
            assert sessions[0] == sessions[1]
            if not selection:
                assert sessions[2] != sessions[1]
