"""Tests for the eval-suites REST API routes.

A suite registered on the OS is listed with its cases, and ``POST /eval-suites/{id}/runs``
persists one eval run of type ``suite`` whose ``eval_data`` is the ``SuiteResult`` payload,
so the pass rate shows up in ``GET /eval-runs`` like any other eval.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from functools import partial
from statistics import stdev
from types import SimpleNamespace
from unittest.mock import patch

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.agent.agent import Agent
from agno.db.base import BaseDb
from agno.db.in_memory import InMemoryDb
from agno.db.schemas.evals import EvalRunRecord, EvalType
from agno.db.schemas.scheduler import SCHEDULE_OWNER_HEADER
from agno.db.sqlite import SqliteDb
from agno.eval import Case, EvalSuite, SuiteResult
from agno.eval.comparison import compare_saved
from agno.exceptions import RunCancelledException
from agno.job_queue.config import QueueConfig
from agno.job_queue.store import InMemoryQueueStore
from agno.models.response import ToolExecution
from agno.os import AgentOS, AgentOSSettings
from agno.os.authz import PLATFORM, READ, RUN, Authorization, Role
from agno.os.config import AuthorizationConfig
from agno.os.job_queue import QueueWorker
from agno.os.routers.evals.utils import arun_queued_eval_suite
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.cancel import acleanup_run, ais_cancelled
from agno.session import AgentSession
from agno.team import Team


def _counts(summary: dict) -> dict:
    """The summary's counts and status, without its duration and metrics."""
    return {key: summary[key] for key in ("total", "passed", "failed", "status")}


JWT_SECRET = "test-secret-for-eval-suites-router"
TEST_OS_ID = "test-eval-suites-router-os"


def create_token(user_id: str, scopes: list[str] | None = None) -> str:
    # Running a suite executes the target agent. Pass [] to rely entirely on managed roles.
    if scopes is None:
        scopes = ["evals:read", "evals:write", "agents:assistant:read", "agents:assistant:run"]
    payload = {
        "sub": user_id,
        "aud": TEST_OS_ID,
        "scopes": scopes,
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def auth_header(user_id: str) -> dict:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _holds_lease() -> bool:
    return True


async def _tool_run(*args, **kwargs):
    """A run that cleanly executed the expected tool, so the reliability check needs no model."""
    yield RunOutput(
        content="50",
        status=RunStatus.completed,
        tools=[ToolExecution(tool_call_id="call_multiply", tool_name="multiply", tool_args={"a": 10, "b": 5})],
    )


@pytest.fixture
def db():
    return InMemoryDb()


@pytest.fixture
def suite(db):
    from agno.eval.metrics import ToolCalls

    agent = Agent(id="assistant", name="Assistant", db=db)
    return EvalSuite(
        id="assistant-quality",
        name="Assistant quality",
        metrics=[ToolCalls()],
        agent=agent,
        cases=(
            Case(name="multiplies", input="10 times 5", expected_tool_calls=("multiply",), tags=("smoke",)),
            Case(name="adds", input="10 plus 5", expected_tool_calls=("add",)),
        ),
    )


@pytest.fixture
def client(db, suite):
    """Isolation-enabled client: the router stamps the caller as the run's owner."""
    agent_os = AgentOS(
        id=TEST_OS_ID,
        agents=[suite.agent],
        evals=[suite],
        db=db,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[JWT_SECRET],
            algorithm="HS256",
            user_isolation=True,
        ),
    )
    return TestClient(agent_os.get_app())


@pytest.fixture
def queued(db, suite):
    """A client whose app has a durable queue worker; the worker never runs, so a 202 means a ticket was
    enqueued and the tests call the queued runner themselves."""
    agent_os = AgentOS(id=TEST_OS_ID, agents=[suite.agent], evals=[suite], db=db)
    app = agent_os.get_app()
    store = InMemoryQueueStore()
    queue_worker = SimpleNamespace(store=store, config=QueueConfig(durable=True))
    queue_worker.acancel_queued_eval_suite = partial(QueueWorker.acancel_queued_eval_suite, queue_worker)
    queue_worker._eval_suite_handles = lambda: (agent_os.dbs, None, None, None)
    app.state.queue_worker = queue_worker
    return SimpleNamespace(client=TestClient(app), store=store, dbs=agent_os.dbs, agents=[suite.agent])


def test_eval_suites_are_listed_with_their_cases(client):
    resp = client.get("/eval-suites", headers=auth_header("alice"))
    assert resp.status_code == 200
    assert resp.json() == [
        {
            "id": "assistant-quality",
            "name": "Assistant quality",
            "description": None,
            "cases": [
                {
                    "name": "multiplies",
                    "agent_id": "assistant",
                    "team_id": None,
                    "tags": ["smoke"],
                    "timeout_seconds": None,
                },
                {"name": "adds", "agent_id": "assistant", "team_id": None, "tags": [], "timeout_seconds": None},
            ],
        }
    ]
    assert client.get("/eval-suites/assistant-quality", headers=auth_header("alice")).json() == resp.json()[0]


def test_unknown_eval_suite_is_404(client):
    assert client.get("/eval-suites/nope", headers=auth_header("alice")).status_code == 404
    assert client.post("/eval-suites/nope/runs", json={}, headers=auth_header("alice")).status_code == 404


def test_run_eval_suite_persists_one_suite_run(client, db):
    """The response id is the persisted run_id, eval_data is the SuiteResult payload, and the
    run is stamped with the suite's agent so it is found under GET /eval-runs?agent_id=."""
    with patch.object(Agent, "arun", side_effect=_tool_run):
        resp = client.post("/eval-suites/assistant-quality/runs", json={}, headers=auth_header("alice"))
    assert resp.status_code == 200
    body = resp.json()
    assert body["eval_type"] == "suite"
    assert body["agent_id"] == "assistant"
    assert body["name"] == "Assistant quality"
    assert body["user_id"] == "alice"
    assert _counts(body["eval_data"]["summary"]) == {"total": 2, "passed": 1, "failed": 1, "status": "FAIL"}
    assert [(case["name"], case["passed"]) for case in body["eval_data"]["cases"]] == [
        ("multiplies", True),
        ("adds", False),
    ]
    assert body["eval_input"] == {
        "suite_id": "assistant-quality",
        "tag": None,
        "case_name": None,
        "default_timeout": 120,
    }

    rows, total = db.get_eval_runs(deserialize=False, eval_type=["suite"])
    assert total == 1
    assert rows[0]["run_id"] == body["id"]
    assert rows[0]["user_id"] == "alice"
    listed = client.get("/eval-runs?agent_id=assistant&eval_types=suite", headers=auth_header("alice")).json()["data"]
    assert [row["id"] for row in listed] == [body["id"]]
    assert client.get(f"/eval-runs/{body['id']}", headers=auth_header("alice")).json()["eval_data"] == body["eval_data"]
    # and it is not visible to another user
    assert client.get("/eval-runs", headers=auth_header("bob")).json()["data"] == []


def test_run_eval_suite_selects_by_tag_or_name(client, db):
    with patch.object(Agent, "arun", side_effect=_tool_run):
        by_tag = client.post("/eval-suites/assistant-quality/runs", json={"tag": "smoke"}, headers=auth_header("alice"))
        by_name = client.post(
            "/eval-suites/assistant-quality/runs", json={"case_name": "adds"}, headers=auth_header("alice")
        )
        none = client.post("/eval-suites/assistant-quality/runs", json={"tag": "nightly"}, headers=auth_header("alice"))
    assert [case["name"] for case in by_tag.json()["eval_data"]["cases"]] == ["multiplies"]
    assert by_tag.json()["eval_data"]["summary"]["status"] == "PASS"
    assert by_tag.json()["eval_data"]["sampled"]
    assert [case["name"] for case in by_name.json()["eval_data"]["cases"]] == ["adds"]
    assert none.status_code == 400
    _, total = db.get_eval_runs(deserialize=False)
    assert total == 2


@pytest.fixture
def role_client(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "roles.db"))
    authz = Authorization(
        db=db,
        verification_keys=[JWT_SECRET],
        algorithm="HS256",
        roles=[
            Role("platform", scopes=READ + RUN + PLATFORM),
            Role("member", scopes=READ + RUN),
            Role("reviewer", scopes=READ + PLATFORM),
        ],
    )
    authz.assign("alice", "platform")
    authz.assign("bob", "platform")
    authz.assign("carol", "member")
    authz.assign("dan", "reviewer")
    agent = Agent(id="assistant", db=db)
    suite = EvalSuite(
        id="math",
        agent=agent,
        cases=(Case(name="multiply", input="10 times 5", criteria="Answers 50", user_id="bob"),),
    )
    agent_os = AgentOS(
        id=TEST_OS_ID, agents=[agent], evals=[suite], db=db, authorization=authz, user_isolation=True, telemetry=False
    )
    return TestClient(agent_os.get_app())


def _role_header(user_id):
    return {"Authorization": f"Bearer {create_token(user_id, scopes=[])}"}


def test_platform_user_can_run_a_registered_suite_from_empty_history(role_client):
    alice, bob = _role_header("alice"), _role_header("bob")
    assert role_client.get("/eval-runs", headers=alice).json()["data"] == []
    assert [suite["id"] for suite in role_client.get("/eval-suites", headers=alice).json()] == ["math"]

    verdict = SimpleNamespace(results=[SimpleNamespace(passed=True, reason="Correct")])
    with (
        patch.object(Agent, "arun", side_effect=_tool_run) as run,
        patch("agno.eval.suite.AgentAsJudgeEval.arun", return_value=verdict),
    ):
        response = role_client.post("/eval-suites/math/runs?background=true", headers=alice, json={})
    assert response.status_code == 202
    assert run.call_args.kwargs["user_id"] == "alice"
    run_id = response.json()["id"]
    path = f"/eval-runs/{run_id}"
    saved = role_client.get(path, headers=alice).json()
    assert saved["user_id"] == "alice"
    assert saved["eval_data"]["summary"]["status"] == "PASS"
    assert role_client.get("/eval-runs", headers=bob).json()["data"] == []
    assert role_client.get(path, headers=bob).status_code == 404
    assert role_client.patch(path, headers=bob, json={"name": "changed"}).status_code == 404
    assert role_client.post(f"{path}/cancel", headers=bob).status_code == 404
    assert (
        role_client.request("DELETE", "/eval-runs", headers=alice, json={"eval_run_ids": [run_id]}).status_code == 403
    )


def test_platform_bundle_still_requires_target_run_access(role_client):
    reviewer = _role_header("dan")
    assert role_client.get("/eval-suites/math", headers=reviewer).status_code == 200
    with patch.object(Agent, "arun") as run:
        response = role_client.post("/eval-suites/math/runs?background=true", headers=reviewer, json={})
    assert response.status_code == 403
    run.assert_not_called()
    assert role_client.get("/eval-runs", headers=reviewer).json()["data"] == []


@pytest.mark.parametrize("user_id, status", [(None, 401), ("carol", 403)])
def test_anonymous_and_member_cannot_access_evals(role_client, user_id, status):
    headers = _role_header(user_id) if user_id else {}
    assert role_client.get("/eval-suites", headers=headers).status_code == status
    assert role_client.get("/eval-runs", headers=headers).status_code == status
    with patch.object(Agent, "arun") as run:
        assert role_client.post("/eval-suites/math/runs", headers=headers, json={}).status_code == status
    run.assert_not_called()


def test_run_eval_suite_requires_run_access_on_the_target(client, db):
    """Same gate as a single eval: evals:write alone does not let the caller execute the agent."""
    headers = {"Authorization": f"Bearer {create_token('alice', scopes=['evals:read', 'evals:write'])}"}
    with patch.object(Agent, "arun", side_effect=_tool_run) as arun:
        resp = client.post("/eval-suites/assistant-quality/runs", json={}, headers=headers)
    assert resp.status_code == 403
    assert arun.call_count == 0
    _, total = db.get_eval_runs(deserialize=False)
    assert total == 0


def test_post_eval_runs_refuses_the_suite_type(client):
    body = {"eval_type": "suite", "agent_id": "assistant", "input": "10 times 5"}
    headers = {"Authorization": f"Bearer {create_token('alice', scopes=['evals:write', 'agents:assistant:run'])}"}
    resp = client.post("/eval-runs", json=body, headers=headers)
    assert resp.status_code == 400
    assert "POST /eval-suites/{suite_id}/runs" in resp.json()["detail"]


def test_eval_suite_without_an_id_or_cases_is_dropped(db, suite):
    """A suite never stops the OS: one with no id or no cases is not served, the rest still are."""
    agent = suite.agent
    no_id = EvalSuite(id="", cases=suite.cases)
    no_cases = EvalSuite(id="empty", cases=())
    agent_os = AgentOS(id=TEST_OS_ID, agents=[agent], evals=[no_id, no_cases, suite], db=db, telemetry=False)
    assert [eval_suite.id for eval_suite in agent_os._eval_suites] == ["assistant-quality"]


def test_eval_suite_targeting_an_unregistered_agent_is_dropped(db, suite):
    agent_os = AgentOS(id=TEST_OS_ID, agents=[Agent(id="other", db=db)], evals=[suite], db=db, telemetry=False)
    client = TestClient(agent_os.get_app())
    assert agent_os._eval_suites is None
    assert client.get("/eval-suites").json() == []


def test_eval_suite_routes_need_the_evals_scopes(client):
    headers = {"Authorization": f"Bearer {create_token('alice', scopes=['agents:assistant:run'])}"}
    assert client.get("/eval-suites", headers=headers).status_code == 403
    assert client.post("/eval-suites/assistant-quality/runs", json={}, headers=headers).status_code == 403


def test_eval_suite_over_an_agent_and_a_team_is_dropped(db):
    """A suite runs one agent or team; a mixed one is not served and the OS still starts."""
    agent = Agent(id="assistant", name="Assistant", db=db)
    team = Team(id="helpers", name="Helpers", members=[agent], db=db)
    mixed = EvalSuite(
        id="mixed",
        cases=(
            Case(name="agent-case", agent=agent, input="10 times 5", expected_tool_calls=("multiply",)),
            Case(name="team-case", team=team, input="10 times 5", expected_tool_calls=("multiply",)),
        ),
    )
    agent_os = AgentOS(id=TEST_OS_ID, agents=[agent], teams=[team], evals=[mixed], db=db, telemetry=False)
    assert agent_os._eval_suites is None
    assert TestClient(agent_os.get_app()).get("/eval-suites").json() == []


def _posted_suite(**overrides):
    body = {
        "name": "Posted suite",
        "cases": [
            {"name": "multiplies", "agent_id": "assistant", "input": "10 times 5", "expected_tool_calls": ["multiply"]},
            {"name": "adds", "agent_id": "assistant", "input": "10 plus 5", "expected_tool_calls": ["add"]},
        ],
    }
    body.update(overrides)
    return body


def test_posted_selection_is_a_sample_unless_it_covers_every_case(client):
    with patch.object(Agent, "arun", side_effect=_tool_run):
        body = _posted_suite(case_name="multiplies")
        result = client.post("/eval-suites", json=body, headers=auth_header("alice")).json()["eval_data"]
        assert result["sampled"] and result["summary"]["status"] == "PASS"
        whole = _posted_suite(cases=[_posted_suite()["cases"][0]], case_name="multiplies")
        result = client.post("/eval-suites", json=whole, headers=auth_header("alice")).json()["eval_data"]
        assert not result["sampled"]


def test_run_eval_suite_from_body_persists_one_suite_run(client, db):
    """The posted cases run like a registered suite and the body is saved as eval_input for reruns."""
    with patch.object(Agent, "arun", side_effect=_tool_run):
        resp = client.post("/eval-suites", json=_posted_suite(), headers=auth_header("alice"))
    assert resp.status_code == 200
    body = resp.json()
    assert body["eval_type"] == "suite"
    assert body["name"] == "Posted suite"
    assert body["agent_id"] == "assistant"
    assert body["user_id"] == "alice"
    assert _counts(body["eval_data"]["summary"]) == {"total": 2, "passed": 1, "failed": 1, "status": "FAIL"}
    assert body["eval_input"]["cases"][0]["name"] == "multiplies"
    rows, total = db.get_eval_runs(deserialize=False, eval_type=["suite"])
    assert total == 1
    assert rows[0]["run_id"] == body["id"]


def test_run_eval_suite_from_body_rejects_a_bad_body(client):
    no_checks = _posted_suite(cases=[{"name": "x", "agent_id": "assistant", "input": "q"}])
    assert client.post("/eval-suites", json=no_checks, headers=auth_header("alice")).status_code == 422
    typo = _posted_suite(cases=[{**_posted_suite()["cases"][0], "criterias": "k"}])
    assert client.post("/eval-suites", json=typo, headers=auth_header("alice")).status_code == 422
    repeated = _posted_suite(cases=[_posted_suite()["cases"][0]] * 2)
    assert client.post("/eval-suites", json=repeated, headers=auth_header("alice")).status_code == 422
    selector_typo = {"name": "adds"}
    assert (
        client.post("/eval-suites/assistant-quality/runs", json=selector_typo, headers=auth_header("alice")).status_code
        == 422
    )


def test_run_eval_suite_from_body_unknown_agent_is_404(client):
    body = _posted_suite(cases=[{"name": "x", "agent_id": "ghost", "input": "q", "criteria": "k"}])
    headers = {"Authorization": f"Bearer {create_token('alice', scopes=['evals:write', 'agents:ghost:run'])}"}
    resp = client.post("/eval-suites", json=body, headers=headers)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Agent with id 'ghost' not found"


def test_run_eval_suite_from_body_requires_run_access_on_the_target(client, db):
    headers = {"Authorization": f"Bearer {create_token('alice', scopes=['evals:read', 'evals:write'])}"}
    with patch.object(Agent, "arun", side_effect=_tool_run) as arun:
        resp = client.post("/eval-suites", json=_posted_suite(), headers=headers)
    assert resp.status_code == 403
    assert arun.call_count == 0
    _, total = db.get_eval_runs(deserialize=False)
    assert total == 0


def test_run_eval_suite_from_body_rejects_more_than_one_target(client):
    cases = [
        {"name": "a", "agent_id": "assistant", "input": "q", "criteria": "k"},
        {"name": "b", "team_id": "assistant", "input": "q", "criteria": "k"},
    ]
    resp = client.post("/eval-suites", json=_posted_suite(cases=cases), headers=auth_header("alice"))
    assert resp.status_code == 400
    assert resp.json()["detail"] == "All cases in a suite must run the same agent or team"


def test_run_eval_suite_runs_every_case_as_the_caller(db):
    """A user_id set on a case does not let a caller run as someone else, as on the run routes."""
    agent = Agent(id="assistant", name="Assistant", db=db)
    eval_suite = EvalSuite(
        id="as-ceo",
        cases=(Case(name="c", agent=agent, input="10 times 5", expected_tool_calls=("multiply",), user_id="ceo"),),
    )
    agent_os = AgentOS(
        id=TEST_OS_ID,
        agents=[agent],
        evals=[eval_suite],
        db=db,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[JWT_SECRET], algorithm="HS256", user_isolation=True
        ),
        telemetry=False,
    )
    seen = []

    async def _record_user(*args, **kwargs):
        seen.append(kwargs.get("user_id"))
        async for event in _tool_run():
            yield event

    with patch.object(Agent, "arun", side_effect=_record_user):
        resp = TestClient(agent_os.get_app()).post("/eval-suites/as-ceo/runs", json={}, headers=auth_header("alice"))
    assert resp.status_code == 200
    assert seen == ["alice"]


def test_scheduled_eval_suite_runs_as_the_schedule_owner(db):
    """With isolation off, a scheduled suite still runs and is stored as the schedule's owner."""
    agent = Agent(id="assistant", name="Assistant", db=db)
    eval_suite = EvalSuite(
        id="nightly", cases=(Case(name="c", agent=agent, input="10 times 5", expected_tool_calls=("multiply",)),)
    )
    agent_os = AgentOS(
        id=TEST_OS_ID,
        agents=[agent],
        evals=[eval_suite],
        db=db,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[JWT_SECRET], algorithm="HS256"),
        telemetry=False,
    )
    client = TestClient(agent_os.get_app())
    client.app.state.internal_service_token = "internal"
    seen = []

    async def _record_user(*args, **kwargs):
        seen.append(kwargs.get("user_id"))
        async for event in _tool_run():
            yield event

    with patch.object(Agent, "arun", side_effect=_record_user):
        resp = client.post(
            "/eval-suites/nightly/runs",
            json={},
            headers={"Authorization": "Bearer internal", SCHEDULE_OWNER_HEADER: "bob"},
        )
    assert resp.status_code == 200
    assert seen == ["bob"]
    assert resp.json()["user_id"] == "bob"


def test_eval_routes_keep_instance_settings_after_resync(db, suite):
    settings = AgentOSSettings()
    os = AgentOS(agents=[suite.agent], db=db, evals=[suite], settings=settings, docs_enabled=False, telemetry=False)
    settings.os_security_key = "test-eval-key"
    app = os.get_app()
    client = TestClient(app)
    for resync in (False, True):
        if resync:
            os.resync(app)
        assert client.get("/eval-suites").status_code == 401
        response = client.get("/eval-suites", headers={"Authorization": "Bearer test-eval-key"})
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [suite.id]


def test_eval_suite_dropped_at_startup_is_served_after_resync(db, suite):
    """A suite dropped because its agent was not registered is served once the agent is added and the OS resyncs."""
    agent_os = AgentOS(id=TEST_OS_ID, evals=[suite], db=db, telemetry=False)
    app = agent_os.get_app()
    assert TestClient(app).get("/eval-suites").json() == []

    agent_os.agents = [suite.agent]
    agent_os.resync(app)

    assert [eval_suite["id"] for eval_suite in TestClient(app).get("/eval-suites").json()] == ["assistant-quality"]
    assert app.state.eval_suites == [suite]


def test_eval_suites_are_listed_only_for_readable_targets(db):
    """A caller sees a suite only if it may read the suite's agent, as GET /agents filters."""
    sales = Agent(id="sales", name="Sales", db=db)
    hr = Agent(id="hr", name="HR", db=db)
    sales_suite = EvalSuite(id="sales-quality", cases=(Case(name="c", agent=sales, input="q", criteria="k"),))
    hr_suite = EvalSuite(id="hr-quality", cases=(Case(name="c", agent=hr, input="q", criteria="k"),))
    agent_os = AgentOS(
        id=TEST_OS_ID,
        agents=[sales, hr],
        evals=[sales_suite, hr_suite],
        db=db,
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[JWT_SECRET], algorithm="HS256"),
        telemetry=False,
    )
    client = TestClient(agent_os.get_app())
    headers = {"Authorization": f"Bearer {create_token('alice', scopes=['evals:read', 'agents:sales:read'])}"}
    assert [suite["id"] for suite in client.get("/eval-suites", headers=headers).json()] == ["sales-quality"]
    assert client.get("/eval-suites/sales-quality", headers=headers).status_code == 200
    assert client.get("/eval-suites/hr-quality", headers=headers).status_code == 404


def test_run_eval_suite_from_body_uses_each_case_judge_model(client):
    """A posted case can name its judge, as Case(judge_model=...) does in Python."""
    cases = [
        {
            "name": "a",
            "agent_id": "assistant",
            "input": "q",
            "criteria": "k",
            "judge_model_id": "claude-sonnet-5-5",
            "judge_model_provider": "anthropic",
        },
        {"name": "b", "agent_id": "assistant", "input": "q", "criteria": "k"},
    ]
    seen = {}

    async def _capture(selected, **kwargs):
        seen.update({case.name: case.judge_model for case in selected})
        return SuiteResult(results=[])

    with patch("agno.os.routers.evals.evals.arun_cases", side_effect=_capture):
        resp = client.post("/eval-suites", json=_posted_suite(cases=cases), headers=auth_header("alice"))
    assert resp.status_code == 200
    assert seen["a"].id == "claude-sonnet-5-5"
    assert seen["b"] is None
    half = [{"name": "c", "agent_id": "assistant", "input": "q", "criteria": "k", "judge_model_id": "x"}]
    assert client.post("/eval-suites", json=_posted_suite(cases=half), headers=auth_header("alice")).status_code == 422


def test_run_eval_suite_from_body_forwards_session_fields(client):
    """A posted case carries the same run arguments a Python Case does."""
    case = {
        **_posted_suite()["cases"][0],
        "session_id": "chat-1",
        "session_state": {"plan": "pro"},
        "metadata": {"k": 1},
    }
    seen = []

    async def _capture(selected, **kwargs):
        seen.extend(selected)
        return SuiteResult(results=[])

    with patch("agno.os.routers.evals.evals.arun_cases", side_effect=_capture):
        resp = client.post("/eval-suites", json=_posted_suite(cases=[case]), headers=auth_header("alice"))
    assert resp.status_code == 200
    assert seen[0].session_id == "chat-1"
    assert seen[0].session_state == {"plan": "pro"}
    assert seen[0].metadata == {"k": 1}


def test_run_eval_suite_from_body_checks_run_access_before_the_lookup(client):
    """A caller without run rights gets 403 before the target is looked up, so ids cannot be probed."""
    headers = {"Authorization": f"Bearer {create_token('alice', scopes=['evals:write'])}"}
    with patch("agno.os.routers.evals.utils.get_agent_by_id") as lookup:
        resp = client.post("/eval-suites", json=_posted_suite(), headers=headers)
    assert resp.status_code == 403
    assert lookup.call_count == 0


def test_run_eval_suite_refuses_another_users_pinned_session(db):
    """A case pinned to a session owned by someone else is refused before any model call."""
    agent = Agent(id="assistant", name="Assistant", db=db)
    pinned = EvalSuite(
        id="pinned",
        cases=(Case(name="c", agent=agent, input="q", expected_tool_calls=("multiply",), session_id="conv-1"),),
    )
    agent_os = AgentOS(
        id=TEST_OS_ID,
        agents=[agent],
        evals=[pinned],
        db=db,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[JWT_SECRET], algorithm="HS256", user_isolation=True
        ),
    )
    client = TestClient(agent_os.get_app())
    db.upsert_session(AgentSession(session_id="conv-1", agent_id="assistant", user_id="alice"))
    with patch.object(Agent, "arun", side_effect=_tool_run) as arun:
        resp = client.post("/eval-suites/pinned/runs", json={}, headers=auth_header("bob"))
    assert resp.status_code == 404
    assert arun.call_count == 0


def test_run_eval_suite_from_body_strips_runtime_metadata_keys(client):
    """A posted case cannot forge the version stamp or dispatch lineage, as on the run routes."""
    forged = {"agno_component_version": 99, "agno_dispatch_depth": 0, "team": "ok"}
    case = {**_posted_suite()["cases"][0], "metadata": forged}
    seen = []

    async def _capture(selected, **kwargs):
        seen.extend(selected)
        return SuiteResult(results=[])

    with patch("agno.os.routers.evals.evals.arun_cases", side_effect=_capture):
        resp = client.post("/eval-suites", json=_posted_suite(cases=[case]), headers=auth_header("alice"))
    assert resp.status_code == 200
    assert seen[0].metadata == {"team": "ok"}


def test_run_eval_suite_in_background_stores_a_running_row_then_the_result(client, db):
    """With background=true the run is answered 202 as RUNNING and owned by the caller; the cases run
    after the response and the same row then holds the result."""
    with patch.object(Agent, "arun", side_effect=_tool_run):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 202
    body = resp.json()
    assert _counts(body["eval_data"]["summary"]) == {"total": 2, "passed": 0, "failed": 0, "status": "RUNNING"}
    assert body["eval_data"]["cases"] == []
    assert list(body["eval_data"]["manifest"]["cases"]) == ["multiplies", "adds"]
    assert body["user_id"] == "alice"

    # TestClient runs the background task before returning, so the row already holds the result.
    finished = client.get(f"/eval-runs/{body['id']}", headers=auth_header("alice")).json()
    assert _counts(finished["eval_data"]["summary"]) == {"total": 2, "passed": 1, "failed": 1, "status": "FAIL"}
    assert [case["name"] for case in finished["eval_data"]["cases"]] == ["multiplies", "adds"]
    rows, total = db.get_eval_runs(deserialize=False, eval_type=["suite"])
    assert total == 1
    assert client.get(f"/eval-runs/{body['id']}", headers=auth_header("bob")).status_code == 404


def test_run_eval_suite_in_background_stores_an_error_when_the_run_fails(client):
    """A failed background run leaves the row as ERROR, never RUNNING."""
    with patch("agno.os.routers.evals.utils._arun_selected", side_effect=RuntimeError("judge unavailable")):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 202
    finished = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    assert finished["eval_data"]["summary"]["status"] == "ERROR"
    assert finished["eval_data"]["error"] == "judge unavailable"


def test_run_eval_suite_in_background_with_a_failing_metric_stores_an_error(client):
    """A metric that raises leaves the row as ERROR with its finished cases, never RUNNING."""
    from agno.eval.metrics import ToolCalls

    def aggregate(self, values):
        if values:
            raise ValueError("metric broke")
        return None

    with patch.object(Agent, "arun", side_effect=_tool_run), patch.object(ToolCalls, "aggregate", aggregate):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 202
    finished = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    assert finished["eval_data"]["summary"]["status"] == "ERROR"
    assert [case["name"] for case in finished["eval_data"]["cases"]] == ["multiplies", "adds"]


@pytest.mark.parametrize("background", [False, True])
def test_a_metric_that_cannot_reduce_no_values_still_runs(client, background):
    """No case has finished when a background run is accepted, so its metrics have nothing to reduce yet."""
    from agno.eval.metrics import ToolCalls

    url = f"/eval-suites/assistant-quality/runs?background={str(background).lower()}"
    with (
        patch.object(Agent, "arun", side_effect=_tool_run),
        patch.object(ToolCalls, "aggregate", lambda self, values: max(values)),
    ):
        resp = client.post(url, json={}, headers=auth_header("alice"))
    assert resp.status_code == (202 if background else 200)
    finished = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    assert finished["eval_data"]["summary"]["status"] == "FAIL"
    assert finished["eval_data"]["measurements"][0]["count"] == 2


def test_run_eval_suite_with_a_failing_metric_stores_an_error(client):
    """The model calls are already paid for, so a metric that raises keeps their cases on an ERROR row."""
    from agno.eval.metrics import ToolCalls

    with (
        patch.object(Agent, "arun", side_effect=_tool_run),
        patch.object(ToolCalls, "aggregate", side_effect=ValueError("metric broke")),
    ):
        resp = client.post("/eval-suites/assistant-quality/runs", json={}, headers=auth_header("alice"))
    assert resp.status_code == 200
    stored = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    for eval_data in (resp.json()["eval_data"], stored["eval_data"]):
        assert eval_data["summary"]["status"] == "ERROR"
        assert eval_data["error"] == "metric broke"
        assert [case["name"] for case in eval_data["cases"]] == ["multiplies", "adds"]


def test_checkpoint_keeps_the_finished_case_when_a_metric_raises(queued, suite, db):
    """A metric that needs more values than have finished must not cost the retry a paid case."""
    from dataclasses import replace

    from agno.eval.metrics import ToolCalls

    # Untagged: a tag that covers one case never has the two values stdev needs.
    suite = replace(suite, cases=[replace(case, tags=()) for case in suite.cases])
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    ticket = asyncio.run(queued.store.get_job(run_id))
    calls = []

    async def answer(*args, **kwargs):
        calls.append(kwargs["input"])
        if len(calls) == 2:
            asyncio.current_task().cancel()
            await asyncio.sleep(0)
        async for event in _tool_run():
            yield event

    def attempt(number):
        job = {**ticket, "attempt": number}
        return asyncio.run(arun_queued_eval_suite(queued.dbs, queued.agents, None, [suite], job, _holds_lease))

    with (
        patch.object(Agent, "arun", side_effect=answer),
        patch.object(ToolCalls, "aggregate", lambda self, values: stdev(values)),
    ):
        with pytest.raises(asyncio.CancelledError):
            attempt(1)
        saved = db.get_eval_run(run_id).eval_data
        assert saved["summary"]["status"] == "RUNNING"
        assert [case["name"] for case in saved["cases"]] == ["multiplies"]
        assert attempt(2)
    assert calls == ["10 times 5", "10 plus 5", "10 plus 5"]
    assert db.get_eval_run(run_id).eval_data["measurements"][0]["count"] == 2


def test_run_eval_suite_in_background_cancelled_by_a_shutdown_is_cancelled(client):
    """A shutdown cancels the background run: the row is CANCELLED, as a cancelled background agent run is."""
    with patch("agno.os.routers.evals.utils._arun_selected", side_effect=asyncio.CancelledError()):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 202
    finished = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    assert finished["eval_data"]["summary"]["status"] == "CANCELLED"


def test_run_eval_suite_from_body_in_background_is_answered_202(client):
    case = {"name": "multiplies", "agent_id": "assistant", "input": "10 times 5", "expected_tool_calls": ["multiply"]}
    with patch.object(Agent, "arun", side_effect=_tool_run):
        resp = client.post(
            "/eval-suites?background=true", json=_posted_suite(cases=[case]), headers=auth_header("alice")
        )
    assert resp.status_code == 202
    assert resp.json()["eval_data"]["summary"]["status"] == "RUNNING"
    finished = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    assert finished["eval_data"]["summary"]["status"] == "PASS"


def test_run_eval_suite_in_background_still_refuses_an_unknown_tag(client, db):
    resp = client.post(
        "/eval-suites/assistant-quality/runs?background=true", json={"tag": "nope"}, headers=auth_header("alice")
    )
    assert resp.status_code == 400
    assert db.get_eval_runs(deserialize=False, eval_type=["suite"])[1] == 0


def test_registered_eval_suite_runs_on_a_copy_of_the_agent(client, suite):
    """The cases run on a per-request copy, as every other run route does, never on the shared instance."""
    with patch.object(Agent, "arun", autospec=True, side_effect=_tool_run) as arun:
        resp = client.post("/eval-suites/assistant-quality/runs", json={}, headers=auth_header("alice"))
    assert resp.status_code == 200
    ran_on = {id(call.args[0]) for call in arun.call_args_list}
    assert ran_on and id(suite.agent) not in ran_on


def test_run_eval_suite_from_body_does_not_store_case_dependencies(client, db):
    """A run's dependencies are never stored, so they stay out of the eval_input GET /eval-runs returns."""
    case = {
        "name": "multiplies",
        "agent_id": "assistant",
        "input": "10 times 5",
        "expected_tool_calls": ["multiply"],
        "dependencies": {"api_key": "secret"},
        "session_state": {"step": 1},
    }
    with patch.object(Agent, "arun", side_effect=_tool_run):
        resp = client.post("/eval-suites", json=_posted_suite(cases=[case]), headers=auth_header("alice"))
    assert resp.status_code == 200
    stored_case = resp.json()["eval_input"]["cases"][0]
    assert "dependencies" not in stored_case
    assert stored_case["session_state"] == {"step": 1}


def test_run_eval_suite_in_background_needs_a_db_that_can_update_the_run(client, db):
    """A db without update_eval_run_data could never replace the running row, so background is refused."""
    with patch.object(InMemoryDb, "update_eval_run_data", BaseDb.update_eval_run_data):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 501
    assert db.get_eval_runs(deserialize=False, eval_type=["suite"])[1] == 0


def test_run_eval_suite_in_background_fails_when_the_running_row_is_not_stored(client):
    with patch.object(InMemoryDb, "create_eval_run", return_value=None):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 500


def test_run_eval_suite_in_background_fails_when_the_owner_is_not_stored(client, db):
    """The poll is scoped to the owner, so a background run whose owner was not stored is removed and refused."""
    with patch.object(InMemoryDb, "update_eval_run_user_id", side_effect=RuntimeError("db down")):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 500
    assert db.get_eval_runs(deserialize=False, eval_type=["suite"])[1] == 0


def _store_suite_run(db, status: str, user_id: str = "alice") -> str:
    """Store a suite run as the background route does, with the given summary status."""
    record = EvalRunRecord(
        run_id=f"suite-run-{status.lower()}",
        eval_type=EvalType.SUITE,
        eval_data={"summary": {"total": 2, "passed": 0, "failed": 0, "status": status}, "cases": []},
        eval_input={"suite_id": "assistant-quality"},
        agent_id="assistant",
        name="Assistant quality",
    )
    db.create_eval_run(record)
    db.update_eval_run_user_id(eval_run_id=record.run_id, user_id=user_id)
    return record.run_id


@pytest.fixture
def cancelled_run_ids():
    """The run ids a test registers a cancellation for, cleaned up after it."""
    run_ids: list[str] = []
    yield run_ids
    for run_id in run_ids:
        asyncio.run(acleanup_run(run_id))


def test_cancel_eval_run_registers_the_cancellation_of_a_running_suite_run(client, db, cancelled_run_ids):
    run_id = _store_suite_run(db, "RUNNING")
    cancelled_run_ids.append(run_id)
    resp = client.post(f"/eval-runs/{run_id}/cancel", headers=auth_header("alice"))
    assert resp.status_code == 200
    assert resp.json() == {}
    assert asyncio.run(ais_cancelled(run_id))
    # The run is kept: the cases it stops write CANCELLED on it.
    assert db.get_eval_run(eval_run_id=run_id) is not None


def test_cancel_eval_run_of_a_finished_run_registers_nothing(client, db):
    run_id = _store_suite_run(db, "PASS")
    resp = client.post(f"/eval-runs/{run_id}/cancel", headers=auth_header("alice"))
    assert resp.status_code == 200
    assert not asyncio.run(ais_cancelled(run_id))


def test_cancel_eval_run_of_another_users_run_is_404(client, db):
    run_id = _store_suite_run(db, "RUNNING")
    assert client.post(f"/eval-runs/{run_id}/cancel", headers=auth_header("bob")).status_code == 404
    assert client.post("/eval-runs/missing/cancel", headers=auth_header("alice")).status_code == 404
    assert not asyncio.run(ais_cancelled(run_id))


def test_cancel_eval_run_is_gated_like_starting_the_run(client, db):
    """Cancelling needs evals:write, as starting the run does, and run on its agent, as the cancel routes need."""
    run_id = _store_suite_run(db, "RUNNING")
    read_only = {"Authorization": f"Bearer {create_token('alice', scopes=['evals:read', 'agents:assistant:run'])}"}
    assert client.post(f"/eval-runs/{run_id}/cancel", headers=read_only).status_code == 403
    no_run = {"Authorization": f"Bearer {create_token('alice', scopes=['evals:read', 'evals:write'])}"}
    assert client.post(f"/eval-runs/{run_id}/cancel", headers=no_run).status_code == 403
    assert not asyncio.run(ais_cancelled(run_id))


def test_run_eval_suite_in_background_cancelled_while_its_cases_run_is_cancelled(client):
    """A cancellation registered while the cases run stops them, and the row is kept as CANCELLED."""
    stopped = []

    async def slow_run(*args, **kwargs):
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            stopped.append(True)
            raise
        yield RunOutput(content="50", status=RunStatus.completed)

    with (
        patch.object(Agent, "arun", side_effect=slow_run),
        patch("agno.os.routers.evals.utils.ais_cancelled", return_value=True),
    ):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 202
    finished = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    assert finished["eval_data"]["summary"]["status"] == "CANCELLED"
    assert stopped == [True]
    # The run's cancellation is cleaned up when it ends.
    assert not asyncio.run(ais_cancelled(resp.json()["id"]))


def test_run_eval_suite_in_background_cancelled_before_it_starts_is_cancelled(client):
    """A cancellation stored before the run gets a slot stops it before any case runs."""
    with (
        patch.object(Agent, "arun", side_effect=_tool_run) as arun,
        patch("agno.run.cancel.ais_cancelled", return_value=True),
    ):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    assert resp.status_code == 202
    finished = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    assert finished["eval_data"]["summary"]["status"] == "CANCELLED"
    assert arun.call_count == 0


def _delete_header(user_id: str) -> dict:
    return {"Authorization": f"Bearer {create_token(user_id, scopes=['evals:read', 'evals:delete'])}"}


def test_deleting_a_running_suite_run_cancels_it(client, db, cancelled_run_ids):
    """A deleted background suite run is cancelled, so its cases stop making model calls."""
    running, finished = _store_suite_run(db, "RUNNING"), _store_suite_run(db, "PASS")
    cancelled_run_ids.append(running)
    resp = client.request(
        "DELETE", "/eval-runs", json={"eval_run_ids": [running, finished]}, headers=_delete_header("alice")
    )
    assert resp.status_code == 204
    assert asyncio.run(ais_cancelled(running))
    assert not asyncio.run(ais_cancelled(finished))


def test_deleting_a_running_suite_run_that_fails_keeps_it_running(client, db):
    """A failed delete withdraws the cancellation, so a run whose row is kept goes on."""
    run_id = _store_suite_run(db, "RUNNING")
    with patch.object(InMemoryDb, "delete_eval_runs", side_effect=RuntimeError("db down")):
        resp = client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]}, headers=_delete_header("alice"))
    assert resp.status_code == 500
    assert not asyncio.run(ais_cancelled(run_id))


def test_deleting_a_running_suite_run_whose_row_is_kept_keeps_it_running(client, db):
    """A database that swallows a failed delete keeps the row, so the run goes on."""
    run_id = _store_suite_run(db, "RUNNING")
    with patch.object(InMemoryDb, "delete_eval_runs", return_value=None):
        resp = client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]}, headers=_delete_header("alice"))
    assert resp.status_code == 204
    assert not asyncio.run(ais_cancelled(run_id))


def test_run_eval_suite_in_background_cancelled_keeps_the_cases_that_finished(client):
    """A cancelled run keeps its finished cases, as a cancelled agent run keeps its output, and the rest are skipped."""
    started_slow = []

    async def run(*args, **kwargs):
        if kwargs.get("input") == "10 plus 5":
            started_slow.append(True)
            await asyncio.sleep(5)
        async for output in _tool_run():
            yield output

    async def cancelled_once_the_second_case_runs(run_id):
        return bool(started_slow)

    with (
        patch.object(Agent, "arun", side_effect=run),
        patch("agno.os.routers.evals.utils.ais_cancelled", side_effect=cancelled_once_the_second_case_runs),
    ):
        resp = client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=auth_header("alice"))
    finished = client.get(f"/eval-runs/{resp.json()['id']}", headers=auth_header("alice")).json()
    assert _counts(finished["eval_data"]["summary"]) == {"total": 2, "passed": 1, "failed": 1, "status": "CANCELLED"}
    first, second = finished["eval_data"]["cases"]
    assert (first["name"], first["passed"]) == ("multiplies", True)
    assert (second["name"], second["skipped"], second["error"]) == (
        "adds",
        True,
        "skipped: suite aborted after cancelled run",
    )


def test_run_eval_suite_whose_case_run_is_cancelled_is_cancelled(client):
    """Cancelling a case's own agent run aborts the suite, so the run reads as cancelled, not failed."""

    async def cancelled_run(*args, **kwargs):
        yield RunOutput(content="", status=RunStatus.cancelled)

    with patch.object(Agent, "arun", side_effect=cancelled_run):
        resp = client.post("/eval-suites/assistant-quality/runs", json={}, headers=auth_header("alice"))
    assert resp.status_code == 200
    eval_data = resp.json()["eval_data"]
    assert eval_data["summary"]["status"] == "CANCELLED"
    assert eval_data["cases"][1]["skipped"] is True


def _remote_client():
    """An eval router over a RemoteDb only, as on an AgentOS whose evals live on a remote AgentOS."""
    from unittest.mock import AsyncMock, MagicMock

    from fastapi import FastAPI

    from agno.os.routers.evals import get_eval_router
    from agno.os.routers.evals.schemas import EvalSchema
    from agno.remote.base import RemoteDb

    remote_db = MagicMock(spec=RemoteDb)
    remote_db.id = "remote-db"
    remote_run = EvalSchema.model_validate(
        {"id": "remote-run", "eval_type": "suite", "eval_data": {"summary": {"status": "PASS"}, "cases": []}}
    )
    remote_db.run_eval_suite = AsyncMock(return_value=remote_run)
    remote_db.run_eval_suite_from_body = AsyncMock(return_value=remote_run)
    remote_db.cancel_eval_run = AsyncMock(return_value=None)
    app = FastAPI()
    app.include_router(get_eval_router(dbs={"remote-db": [remote_db]}))
    return TestClient(app), remote_db


def test_run_eval_suite_on_a_remote_db_is_forwarded_to_the_remote_os():
    """A suite on a RemoteDb runs on the remote AgentOS, as POST /eval-runs forwards a single eval."""
    client, remote_db = _remote_client()
    resp = client.post(
        "/eval-suites/nightly/runs?db_id=remote-db&background=true",
        json={"tag": "smoke"},
        headers={"Authorization": "Bearer token-1"},
    )
    assert resp.status_code == 202
    assert resp.json()["id"] == "remote-run"
    assert remote_db.run_eval_suite.call_args.args == ("nightly",)
    forwarded = remote_db.run_eval_suite.call_args.kwargs
    assert (forwarded["tag"], forwarded["background"], forwarded["db_id"]) == ("smoke", True, "remote-db")
    assert forwarded["headers"] == {"Authorization": "Bearer token-1"}

    body = _posted_suite()
    resp = client.post("/eval-suites?db_id=remote-db", json=body)
    assert resp.status_code == 200
    assert remote_db.run_eval_suite_from_body.call_args.kwargs["cases"][0].agent_id == "assistant"


def test_cancel_on_a_remote_db_is_forwarded_to_the_remote_os():
    client, remote_db = _remote_client()
    assert client.post("/eval-runs/remote-run/cancel?db_id=remote-db").status_code == 200
    assert remote_db.cancel_eval_run.call_args.args == ("remote-run",)


def test_cancel_on_a_remote_db_passes_the_remote_status_through():
    """A remote AgentOS that refuses the cancel is answered with its status, as every remote forward is."""
    import httpx

    client, remote_db = _remote_client()
    remote_response = httpx.Response(
        404,
        json={"detail": "Eval run with id 'nope' not found"},
        request=httpx.Request("POST", "http://remote-os/eval-runs/nope/cancel"),
    )
    remote_db.cancel_eval_run.side_effect = lambda *args, **kwargs: remote_response.raise_for_status()
    os_app = AgentOS(agents=[Agent(id="assistant")]).get_app()
    client.app.add_exception_handler(httpx.HTTPStatusError, os_app.exception_handlers[httpx.HTTPStatusError])
    assert client.post("/eval-runs/nope/cancel?db_id=remote-db").status_code == 404


def test_run_eval_suite_in_background_rides_the_durable_queue(queued, suite):
    """With a durable queue the background run is a ticket a worker finishes, not an in-process task.
    The ticket keeps the posted dependencies so the worker can rerun the cases; the stored eval_input does not."""
    case = {
        "name": "multiplies",
        "agent_id": "assistant",
        "input": "10 times 5",
        "expected_tool_calls": ["multiply"],
        "dependencies": {"api_key": "SECRET-123"},
    }
    resp = queued.client.post("/eval-suites?background=true", json=_posted_suite(cases=[case]))
    assert resp.status_code == 202
    run_id = resp.json()["id"]
    job = asyncio.run(queued.store.get_job(run_id))
    assert job["job_type"] == "eval_suite"
    assert job["payload"]["suite"]["cases"][0]["dependencies"] == {"api_key": "SECRET-123"}
    stored = queued.client.get(f"/eval-runs/{run_id}").json()
    assert stored["eval_data"]["summary"]["status"] == "RUNNING"
    assert "dependencies" not in stored["eval_input"]["cases"][0]

    with patch.object(Agent, "arun", side_effect=_tool_run):
        assert asyncio.run(arun_queued_eval_suite(queued.dbs, queued.agents, None, [suite], job, _holds_lease)) is True
    assert queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]["summary"]["status"] == "PASS"


def test_run_eval_suite_in_background_keeps_a_result_an_earlier_attempt_stored(queued, db, suite):
    """A ticket reclaimed after its row already holds PASS or FAIL settles without running the cases again."""
    resp = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={})
    assert resp.status_code == 202
    run_id = resp.json()["id"]
    job = asyncio.run(queued.store.get_job(run_id))
    finished = {"summary": {"total": 1, "passed": 1, "failed": 0, "status": "PASS"}, "cases": []}
    db.update_eval_run_data(eval_run_id=run_id, eval_data=finished)

    with patch("agno.os.routers.evals.utils._arun_selected") as run_cases:
        assert asyncio.run(arun_queued_eval_suite(queued.dbs, queued.agents, None, [suite], job, _holds_lease)) is True
    assert run_cases.call_count == 0
    assert queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"] == finished


def test_run_eval_suite_in_background_with_a_reused_idempotency_key_returns_the_original_run(queued, db):
    """A retried background submission with the same Idempotency-Key gets the original run, not a second one."""
    headers = {"Idempotency-Key": "suite-retry-1"}
    first = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=headers)
    second = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=headers)
    assert first.status_code == 202
    assert second.status_code == 202
    assert second.json()["id"] == first.json()["id"]
    assert len(queued.store._jobs) == 1
    assert db.get_eval_runs(deserialize=False, eval_type=["suite"])[1] == 1


def test_run_eval_suite_in_background_replay_before_the_prepare_answers_from_the_ticket(queued):
    """A replay that lands before the original prepare wrote the row is answered from the ticket, not a 409."""
    headers = {"Idempotency-Key": "suite-retry-2"}
    with patch.object(InMemoryDb, "create_eval_run", return_value=None):
        first = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=headers)
    assert first.status_code == 500
    job = next(iter(queued.store._jobs.values()))
    job["status"] = "queued"
    second = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=headers)
    assert second.status_code == 202
    assert second.json()["id"] == job["id"]
    assert second.json()["eval_data"]["summary"]["status"] == "RUNNING"


def test_run_eval_suite_in_background_claim_rereads_a_row_the_accepting_request_wrote(queued, db, suite):
    """A claim-time create that loses to the accepting request's own write re-reads the row and runs the suite."""
    resp = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={"tag": "smoke"})
    run_id = resp.json()["id"]
    job = asyncio.run(queued.store.get_job(run_id))
    db.delete_eval_runs(eval_run_ids=[run_id])
    real_create = db.create_eval_run

    def create_after_the_request(eval_run):
        real_create(eval_run)
        return None

    with (
        patch.object(db, "create_eval_run", side_effect=create_after_the_request),
        patch.object(Agent, "arun", side_effect=_tool_run),
    ):
        assert asyncio.run(arun_queued_eval_suite(queued.dbs, queued.agents, None, [suite], job, _holds_lease)) is True
    assert queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]["summary"]["status"] == "PASS"


def test_run_eval_suite_in_background_replay_after_a_delete_answers_the_ticket_status(queued, db):
    """A replay of a run whose ticket was cancelled and whose row is gone is CANCELLED, never RUNNING."""
    headers = {"Idempotency-Key": "suite-retry-3"}
    first = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=headers)
    run_id = first.json()["id"]
    queued.store._jobs[run_id]["status"] = "cancelled"
    db.delete_eval_runs(eval_run_ids=[run_id])
    second = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}, headers=headers)
    assert second.status_code == 202
    assert second.json()["eval_data"]["summary"]["status"] == "CANCELLED"
    assert "error" not in second.json()["eval_data"]


def test_deleting_a_background_eval_suite_run_cancels_its_ticket(queued):
    """Deleting a queued suite run tombstones its waiting ticket and registers its cancellation."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    try:
        assert queued.client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]}).status_code == 204
        assert asyncio.run(queued.store.get_job(run_id))["status"] == "cancelled"
        assert asyncio.run(ais_cancelled(run_id))
    finally:
        asyncio.run(acleanup_run(run_id))


def test_deleting_a_background_eval_suite_run_that_fails_leaves_its_ticket(queued):
    """A delete that fails leaves the waiting ticket, so no cancelled ticket sits over a RUNNING row."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    try:
        with patch.object(InMemoryDb, "delete_eval_runs", side_effect=RuntimeError("db down")):
            resp = queued.client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]})
        assert resp.status_code == 500
        assert asyncio.run(queued.store.get_job(run_id))["status"] == "queued"
        assert not asyncio.run(ais_cancelled(run_id)), "a failed delete withdraws the cancellation"
        assert queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]["summary"]["status"] == "RUNNING"
    finally:
        asyncio.run(acleanup_run(run_id))


def test_eval_run_response_leaves_out_the_queue_attempt(queued, db):
    """The queue fence's attempt stays stored but is left out of the response, as RunSchema leaves it out."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    eval_data = db.get_eval_run(run_id, deserialize=False)["eval_data"]
    db.update_eval_run_data(eval_run_id=run_id, eval_data={**eval_data, "queue_attempt": 2})
    assert "queue_attempt" not in queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]
    assert all("queue_attempt" not in run["eval_data"] for run in queued.client.get("/eval-runs").json()["data"])
    assert db.get_eval_run(run_id, deserialize=False)["eval_data"]["queue_attempt"] == 2


def test_deleting_a_finished_eval_suite_run_registers_no_cancellation(queued, db):
    """A finished suite run has nothing to cancel: deleting it registers no cancellation."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    try:
        eval_data = db.get_eval_run(run_id, deserialize=False)["eval_data"]
        db.update_eval_run_data(
            eval_run_id=run_id, eval_data={**eval_data, "summary": {**eval_data["summary"], "status": "PASS"}}
        )
        assert queued.client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]}).status_code == 204
        assert not asyncio.run(ais_cancelled(run_id))
    finally:
        asyncio.run(acleanup_run(run_id))


def test_deleting_a_background_eval_suite_run_whose_row_is_kept_leaves_its_ticket(queued):
    """A database that swallows a failed delete keeps the row: its ticket and run are left alone."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    try:
        with patch.object(InMemoryDb, "delete_eval_runs", return_value=None):
            assert queued.client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]}).status_code == 204
        assert asyncio.run(queued.store.get_job(run_id))["status"] == "queued"
        assert not asyncio.run(ais_cancelled(run_id))
    finally:
        asyncio.run(acleanup_run(run_id))


def test_deleting_a_background_eval_suite_run_whose_read_fails_deletes_nothing(queued):
    """A delete whose suite-run read fails answers 500 before any row is gone, so the run is never left uncancelled."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    with patch("agno.os.routers.evals.evals.aread_eval_suite_run", side_effect=RuntimeError("db down")):
        resp = queued.client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]})
    assert resp.status_code == 500
    assert asyncio.run(queued.store.get_job(run_id))["status"] == "queued"
    assert queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]["summary"]["status"] == "RUNNING"


def test_deleting_a_claimed_background_eval_suite_run_cancels_it(queued, suite):
    """Deleting a suite run a worker has claimed cancels it there: no case runs and the row is not recreated."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    worker = QueueWorker(
        store=queued.store,
        resolve_component=lambda ctype, cid: None,
        config=QueueConfig(durable=True),
        worker_id="live-worker",
    )
    worker._resolve_eval_suite_handles = lambda: (queued.dbs, queued.agents, None, [suite])
    try:
        claimed = asyncio.run(queued.store.claim_job(worker.worker_id))
        assert queued.client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]}).status_code == 204
        with patch.object(Agent, "arun", side_effect=_tool_run) as arun:
            asyncio.run(worker._execute_claimed(claimed))
        arun.assert_not_called()
        assert asyncio.run(queued.store.get_job(run_id))["status"] == "cancelled"
        assert queued.client.get(f"/eval-runs/{run_id}").status_code == 404
    finally:
        asyncio.run(acleanup_run(run_id))


def test_run_eval_suite_in_background_does_not_recreate_a_row_deleted_after_attempt_1(queued, db, suite):
    """Attempt 1 ensured the row, so a later attempt that finds none treats the run as deleted and runs nothing."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    job = {**asyncio.run(queued.store.get_job(run_id)), "attempt": 2}
    db.delete_eval_runs(eval_run_ids=[run_id])
    with patch.object(Agent, "arun", side_effect=_tool_run) as arun:
        with pytest.raises(RunCancelledException):
            asyncio.run(arun_queued_eval_suite(queued.dbs, queued.agents, None, [suite], job, _holds_lease))
    arun.assert_not_called()
    assert queued.client.get(f"/eval-runs/{run_id}").status_code == 404


def test_run_eval_suite_in_background_fenced_out_result_is_dropped(queued, db, suite):
    """A database with a fenced eval-row write drops a stale attempt's result, as a fenced run save is dropped."""
    from agno.run.status_persist import RunPersistOutcome

    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={"tag": "smoke"}).json()[
        "id"
    ]
    job = asyncio.run(queued.store.get_job(run_id))
    fenced = []

    def update_eval_run_data_in_attempt(eval_run_id, eval_data, expected_attempt):
        fenced.append(expected_attempt)
        return RunPersistOutcome.UPDATED if len(fenced) == 1 else RunPersistOutcome.STALE_ATTEMPT

    db.update_eval_run_data_in_attempt = update_eval_run_data_in_attempt
    try:
        with patch.object(Agent, "arun", side_effect=_tool_run):
            assert (
                asyncio.run(arun_queued_eval_suite(queued.dbs, queued.agents, None, [suite], job, _holds_lease)) is None
            )
    finally:
        del db.update_eval_run_data_in_attempt
    assert fenced == [job["attempt"], job["attempt"]], "the claim stamps the attempt, then the result write is fenced"
    assert queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]["summary"]["status"] == "RUNNING"


def _live_worker(queued, suite):
    worker = QueueWorker(
        store=queued.store,
        resolve_component=lambda ctype, cid: None,
        config=QueueConfig(durable=True),
        worker_id="live-worker",
    )
    worker._resolve_eval_suite_handles = lambda: (queued.dbs, queued.agents, None, [suite])
    return worker


def test_cancelling_a_queued_eval_suite_run_tombstones_its_ticket(queued):
    """A cancel tombstones a ticket no worker claimed yet, row first, as the run cancel routes do."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    try:
        assert queued.client.post(f"/eval-runs/{run_id}/cancel").status_code == 200
        assert asyncio.run(queued.store.get_job(run_id))["status"] == "cancelled"
        assert queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]["summary"]["status"] == "CANCELLED"
    finally:
        asyncio.run(acleanup_run(run_id))


@pytest.mark.parametrize("action", ["cancel", "delete"])
def test_stopping_a_requeued_eval_suite_run_tombstones_its_ticket(queued, db, action):
    """A requeued run waits under its ERROR row: cancelling or deleting it still stops its next attempt."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    eval_data = db.get_eval_run(run_id, deserialize=False)["eval_data"]
    db.update_eval_run_data(
        eval_run_id=run_id, eval_data={**eval_data, "summary": {**eval_data["summary"], "status": "ERROR"}}
    )
    if action == "cancel":
        assert queued.client.post(f"/eval-runs/{run_id}/cancel").status_code == 200
    else:
        assert queued.client.request("DELETE", "/eval-runs", json={"eval_run_ids": [run_id]}).status_code == 204
    assert asyncio.run(queued.store.get_job(run_id))["status"] == "cancelled"


def test_queued_eval_suite_run_cancelled_while_its_cases_run_keeps_the_cases_that_finished(queued, suite):
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    worker = _live_worker(queued, suite)
    started_slow = []

    async def run(*args, **kwargs):
        if kwargs.get("input") == "10 plus 5":
            started_slow.append(True)
            await asyncio.sleep(5)
        async for output in _tool_run():
            yield output

    async def cancelled_once_the_second_case_runs(run_id):
        return bool(started_slow)

    claimed = asyncio.run(queued.store.claim_job(worker.worker_id))
    with (
        patch.object(Agent, "arun", side_effect=run),
        patch("agno.os.routers.evals.utils.ais_cancelled", side_effect=cancelled_once_the_second_case_runs),
    ):
        asyncio.run(worker._execute_claimed(claimed))
    eval_data = queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]
    assert eval_data["summary"]["status"] == "CANCELLED"
    assert [(case["name"], case["skipped"]) for case in eval_data["cases"]] == [("multiplies", False), ("adds", True)]
    assert asyncio.run(queued.store.get_job(run_id))["status"] == "cancelled"


def test_queued_eval_suite_run_cancelled_with_a_failing_metric_keeps_the_cases_that_finished(queued, suite):
    from agno.eval.metrics import ToolCalls

    def aggregate(self, values):
        if values:
            raise ValueError("metric broke")
        return None

    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    worker = _live_worker(queued, suite)
    started_slow = []

    async def run(*args, **kwargs):
        if kwargs.get("input") == "10 plus 5":
            started_slow.append(True)
            await asyncio.sleep(5)
        async for output in _tool_run():
            yield output

    async def cancelled_once_the_second_case_runs(run_id):
        return bool(started_slow)

    claimed = asyncio.run(queued.store.claim_job(worker.worker_id))
    with (
        patch.object(Agent, "arun", side_effect=run),
        patch.object(ToolCalls, "aggregate", aggregate),
        patch("agno.os.routers.evals.utils.ais_cancelled", side_effect=cancelled_once_the_second_case_runs),
    ):
        asyncio.run(worker._execute_claimed(claimed))
    eval_data = queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]
    assert eval_data["summary"]["status"] == "CANCELLED"
    assert [(case["name"], case["skipped"]) for case in eval_data["cases"]] == [("multiplies", False), ("adds", True)]


def test_queued_eval_suite_run_that_times_out_keeps_the_cases_that_finished(queued, suite):
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    worker = _live_worker(queued, suite)
    # Sub-second timeout is not configurable; patch after construction
    worker.config.timeout_seconds = 0.3  # type: ignore[assignment]

    async def run(*args, **kwargs):
        if kwargs.get("input") == "10 plus 5":
            await asyncio.sleep(5)
        async for output in _tool_run():
            yield output

    claimed = asyncio.run(queued.store.claim_job(worker.worker_id))
    with patch.object(Agent, "arun", side_effect=run):
        asyncio.run(worker._execute_claimed(claimed))
    eval_data = queued.client.get(f"/eval-runs/{run_id}").json()["eval_data"]
    assert eval_data["summary"]["status"] == "ERROR"
    assert eval_data["error"] == "Run exceeded timeout_seconds=0.3"
    assert [(case["name"], case["skipped"]) for case in eval_data["cases"]] == [("multiplies", False), ("adds", True)]
    assert asyncio.run(queued.store.get_job(run_id))["status"] == "failed"


def test_claimed_eval_suite_run_whose_row_is_cancelled_is_not_run(queued, db, suite):
    """A row CANCELLED before the claim ran it is honoured: no case runs and the ticket tombstones."""
    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    row = db.get_eval_run(eval_run_id=run_id, deserialize=False)
    db.update_eval_run_data(
        eval_run_id=run_id,
        eval_data={**row["eval_data"], "summary": {**row["eval_data"]["summary"], "status": "CANCELLED"}},
    )
    worker = _live_worker(queued, suite)
    claimed = asyncio.run(queued.store.claim_job(worker.worker_id))
    with patch.object(Agent, "arun", side_effect=_tool_run) as arun:
        asyncio.run(worker._execute_claimed(claimed))
    arun.assert_not_called()
    assert asyncio.run(queued.store.get_job(run_id))["status"] == "cancelled"


def test_composed_registered_suite_persists_checks(db):
    from agno.scorer import OutputScorer, ToolCallScorer

    agent = Agent(id="assistant", db=db)
    registered = EvalSuite(
        "graded",
        (Case("multiply", "question", tags=("math",)),),
        agent=agent,
        scorers=[OutputScorer(required=["50"]), ToolCallScorer(["multiply"])],
    )
    os = AgentOS(
        id=TEST_OS_ID,
        db=db,
        agents=[agent],
        evals=[registered],
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[JWT_SECRET], algorithm="HS256", user_isolation=True
        ),
    )
    with TestClient(os.get_app()) as session, patch.object(Agent, "arun", side_effect=_tool_run):
        url = "/eval-suites/graded/runs"
        assert session.post(url, json={}).status_code in (401, 403)
        run = session.post(url, json={"tag": "math"}, headers=auth_header("alice")).json()
        fetched = session.get("/eval-runs/" + run["id"], headers=auth_header("alice")).json()
        assert [s["status"] for s in fetched["eval_data"]["cases"][0]["scorers"]] == ["PASS", "PASS"]
        assert session.get("/eval-runs", headers=auth_header("bob")).json()["data"] == []


def test_comparison_access_revocation_and_read_only_override(client, db):
    url = "/eval-suites/assistant-quality/runs"
    alice = auth_header("alice")
    bob = auth_header("bob")
    write_only = {"Authorization": f"Bearer {create_token('alice', ['evals:write', 'agents:assistant:run'])}"}
    read_only = {"Authorization": f"Bearer {create_token('alice', ['evals:read'])}"}
    with patch.object(Agent, "arun", side_effect=_tool_run) as run:
        base = client.post(url, headers=alice, json={}).json()
        body = {"baseline_run_id": base["id"]}
        assert client.post(url, json=body, headers=write_only).status_code == 403
        assert client.post(url, json=body, headers=bob).status_code == 404
        assert client.post(url, json=body, headers=read_only).status_code == 403
        assert run.call_count == 2
        other = client.post(url, headers=alice, json={"tag": "smoke"}).json()
        saved = client.post(url, json=body, headers=alice).json()
        path = f"/eval-runs/{saved['id']}"
        assert client.get(path + "/comparison", headers=write_only).status_code == 403
        assert client.get(path + "/comparison", headers=bob).status_code == 404
        assert client.get(path + "/comparison", headers=read_only).json()["summary"]["counts"] == {"unchanged": 2}
        override = client.get(path + "/comparison", params={"baseline_run_id": other["id"]}, headers=alice).json()
        assert override["summary"]["counts"] == {"unchanged": 1}
        assert override["summary"]["sampled"] is True
        assert client.get(path, headers=alice).json()["eval_input"]["baseline_run_id"] == base["id"]
        assert client.get(f"/eval-runs/{other['id']}/comparison", headers=alice).status_code == 400
        assert client.get(f"/eval-runs/{other['id']}/comparison", params=body, headers=alice).status_code == 200
        assert "comparison" not in db.get_eval_run(other["id"]).eval_data
        assert run.call_count == 5
    db.update_eval_run_user_id(base["id"], "bob")
    for deleted in (False, True):
        if deleted:
            db.delete_eval_runs(eval_run_ids=[base["id"]])
        assert client.get(path + "/comparison", headers=alice).status_code == 404
        assert (
            client.get(path + "/comparison", params={"baseline_run_id": other["id"]}, headers=alice).status_code == 200
        )
        for response in [
            client.get(path, headers=alice),
            client.get("/eval-runs", headers=alice),
            client.patch(path, headers=alice, json={"name": "renamed"}),
        ]:
            assert response.status_code == 200
            assert "comparison" not in response.text


@pytest.mark.parametrize(
    "suite_id,status",
    [
        ("wrong", "PASS"),
        ("assistant-quality", "RUNNING"),
        ("assistant-quality", "ERROR"),
        ("assistant-quality", "CANCELLED"),
    ],
)
def test_ineligible_baselines_rejected_before_execution(client, db, suite_id, status):
    db.create_eval_run(
        EvalRunRecord(
            run_id="old",
            eval_type=EvalType.SUITE,
            eval_input={"suite_id": suite_id},
            eval_data={"summary": {"status": status}},
        )
    )
    db.update_eval_run_user_id("old", "alice")
    with patch.object(Agent, "arun") as call:
        response = client.post(
            "/eval-suites/assistant-quality/runs?background=true",
            headers=auth_header("alice"),
            json={"baseline_run_id": "old"},
        )
    assert response.status_code == 400
    call.assert_not_called()
    assert db.get_eval_runs(deserialize=False)[1] == 1


@pytest.mark.parametrize("requeue", [False, True])
def test_reclaimed_attempt_resumes_from_checkpoint_and_rejects_late_writes(queued, db, suite, requeue):
    from agno.os.routers.evals.utils import afail_queued_eval_suite, astore_eval_suite_run_data

    url = "/eval-suites/assistant-quality/runs"
    with patch.object(Agent, "arun", side_effect=_tool_run):
        base = queued.client.post(url, json={}).json()
    run_id = queued.client.post(url + "?background=true", json={"baseline_run_id": base["id"]}).json()["id"]
    ticket = asyncio.run(queued.store.get_job(run_id))
    calls = []

    async def answer(*args, **kwargs):
        calls.append(kwargs["input"])
        if len(calls) == 2:
            asyncio.current_task().cancel()
            await asyncio.sleep(0)
        if len(calls) == 3:
            retry = db.get_eval_run(run_id).eval_data
            assert retry["measurements"][0]["count"] == 1
            assert retry["id"] == run_id
            assert "error" not in retry
        async for event in _tool_run():
            yield event

    def attempt(number):
        job = {**ticket, "attempt": number}
        return asyncio.run(arun_queued_eval_suite(queued.dbs, queued.agents, None, [suite], job, _holds_lease))

    with patch.object(Agent, "arun", side_effect=answer):
        with pytest.raises(asyncio.CancelledError):
            attempt(1)
        partial_data = db.get_eval_run(run_id).eval_data
        if requeue:
            assert asyncio.run(afail_queued_eval_suite(queued.dbs, {**ticket, "attempt": 1}, "interrupted"))
            assert db.get_eval_run(run_id).eval_data["summary"]["status"] == "ERROR"
        # A rolling deployment may reorder questions without changing their definitions.
        from dataclasses import replace

        suite = replace(suite, cases=suite.cases[::-1])
        assert attempt(2)
        assert attempt(2)
    assert calls == ["10 times 5", "10 plus 5", "10 plus 5"]
    for generation in (1, 2):
        assert not asyncio.run(astore_eval_suite_run_data(db, run_id, partial_data, generation))
    result = db.get_eval_run(run_id).eval_data
    assert result["cases"][0] == partial_data["cases"][0]
    assert result["measurements"][0]["count"] == 2


def test_retry_with_a_different_baseline_or_selection_is_not_the_original_run(queued):
    url = "/eval-suites/assistant-quality/runs"
    with patch.object(Agent, "arun", side_effect=_tool_run):
        first, second = (queued.client.post(url, json={}).json()["id"] for _ in range(2))
    headers = {"Idempotency-Key": "same-request"}
    request = {"baseline_run_id": first}
    url += "?background=true"
    accepted = queued.client.post(url, json=request, headers=headers)
    assert accepted.status_code == 202
    assert queued.client.post(url, json=request, headers=headers).json()["id"] == accepted.json()["id"]
    for body in ({}, {"baseline_run_id": second}, {**request, "tag": "smoke"}):
        assert queued.client.post(url, json=body, headers=headers).status_code == 409
    assert len(queued.store._jobs) == 1


def test_eval_router_honors_positional_security_settings(db):
    from fastapi import FastAPI

    from agno.os.routers.evals import get_eval_router
    from agno.os.settings import AgnoAPISettings

    settings = AgnoAPISettings()
    settings.os_security_key = "test-eval-key"
    app = FastAPI()
    app.include_router(get_eval_router({"test": [db]}, None, None, settings))
    client = TestClient(app)
    assert client.get("/eval-suites").status_code == 401
    assert client.get("/eval-suites", headers={"Authorization": "Bearer test-eval-key"}).status_code == 200


def test_failed_queued_run_with_a_failing_metric_stores_an_error(queued, suite, db):
    """A metric that raises leaves the queued row as ERROR with its finished cases, never RUNNING."""
    from agno.eval.metrics import ToolCalls
    from agno.os.routers.evals.utils import EvalSuiteProgress, afail_queued_eval_suite

    def aggregate(self, values):
        if values:
            raise ValueError("metric broke")
        return None

    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    ticket = {**asyncio.run(queued.store.get_job(run_id)), "attempt": 1}
    progress = EvalSuiteProgress()
    with patch.object(Agent, "arun", side_effect=_tool_run), patch.object(ToolCalls, "aggregate", aggregate):
        with pytest.raises(ValueError):
            asyncio.run(
                arun_queued_eval_suite(
                    queued.dbs, queued.agents, None, [suite], ticket, _holds_lease, progress=progress
                )
            )
        assert asyncio.run(afail_queued_eval_suite(queued.dbs, ticket, "metric broke", progress=progress))
    failed = db.get_eval_run(run_id).eval_data
    assert failed["summary"]["status"] == "ERROR"
    assert [case["name"] for case in failed["cases"]] == ["multiplies", "adds"]


def test_requeue_after_timeout_checkpoints_each_previously_skipped_case(queued, suite, db):
    from agno.os.routers.evals.utils import EvalSuiteProgress, afail_queued_eval_suite

    run_id = queued.client.post("/eval-suites/assistant-quality/runs?background=true", json={}).json()["id"]
    ticket = asyncio.run(queued.store.get_job(run_id))
    first = {**ticket, "attempt": 1}
    progress = EvalSuiteProgress(selected=suite._resolve())
    assert asyncio.run(afail_queued_eval_suite(queued.dbs, first, "timeout", progress=progress))
    assert [case["skipped"] for case in db.get_eval_run(run_id).eval_data["cases"]] == [True, True]

    retry = {**ticket, "attempt": 2}
    with patch.object(Agent, "arun", side_effect=_tool_run) as run:
        assert asyncio.run(arun_queued_eval_suite(queued.dbs, queued.agents, None, [suite], retry, _holds_lease))
    assert run.call_count == 2
    assert db.get_eval_run(run_id).eval_data["summary"]["completed"] == 2


@pytest.fixture
def studio_db(tmp_path):
    from agno.db.base import ComponentType

    db = SqliteDb(db_file=str(tmp_path / "targets.db"))
    db.upsert_component(component_id="assistant", component_type=ComponentType.AGENT, user_id="alice")
    db.upsert_config(component_id="assistant", config={"instructions": "First"}, stage="published")
    db.upsert_config(component_id="assistant", config={"instructions": "Second"}, stage="draft")
    return db


@pytest.mark.parametrize("isolation", [True, False])
def test_posted_studio_version_preview_and_comparison(studio_db, isolation):
    agent_os = AgentOS(
        id=TEST_OS_ID,
        db=studio_db,
        telemetry=False,
        authorization=True,
        authorization_config=AuthorizationConfig(
            verification_keys=[JWT_SECRET], algorithm="HS256", user_isolation=isolation
        ),
    )
    client = TestClient(agent_os.get_app())
    alice, bob = auth_header("alice"), auth_header("bob")
    payload = _posted_suite(version=2)
    payload["cases"][0]["metadata"] = {"agno_component_version": 99, "test": True}
    with patch.object(Agent, "arun", autospec=True, side_effect=_tool_run) as run:
        assert client.post("/eval-suites", json=payload, headers=bob).status_code == 404
        assert client.post("/eval-suites", json=_posted_suite(version=99), headers=alice).status_code == 404
        denied = {"Authorization": f"Bearer {create_token('alice', ['evals:write'])}"}
        assert client.post("/eval-suites", json=payload, headers=denied).status_code == 403
        run.assert_not_called()

        baseline = client.post("/eval-suites", json={**payload, "version": None}, headers=alice)
        assert baseline.status_code == 200, baseline.text
        assert baseline.json()["eval_input"]["version"] == 1
        assert run.call_args.args[0].instructions == "First"
        candidate = client.post("/eval-suites", json=payload, headers=alice)
        assert candidate.status_code == 200, candidate.text
        assert run.call_args.args[0].instructions == "Second"
        assert run.call_args.kwargs["user_id"] == "alice"
        assert run.call_args_list[-2].kwargs["metadata"] == {"agno_component_version": 2, "test": True}
        changed = client.post("/eval-suites", json=_posted_suite(version=2), headers=alice).json()
        assert studio_db.get_component("assistant")["current_version"] == 1
    path = "/eval-runs/" + candidate.json()["id"] + "/comparison"
    params = {"baseline_run_id": baseline.json()["id"]}
    if isolation:
        assert client.get(path, params=params, headers=bob).status_code == 404
    result = client.get(path, params=params, headers=alice)
    assert result.status_code == 200, result.text
    comparison = result.json()
    assert comparison["baseline_target"] == {
        "agent_id": "assistant",
        "team_id": None,
        "version": 1,
        "stage": "published",
    }
    assert comparison["candidate_target"] == {"agent_id": "assistant", "team_id": None, "version": 2, "stage": "draft"}
    assert comparison["summary"]["comparable"] == 2
    assert client.get(path, params={"baseline_run_id": changed["id"]}, headers=alice).status_code == 400


def test_posted_code_target_refuses_versions(client):
    with patch.object(Agent, "arun") as run:
        for bad in [0, -1, True, "2", 2**31]:
            assert (
                client.post("/eval-suites", json=_posted_suite(version=bad), headers=auth_header("alice")).status_code
                == 422
            )
        assert (
            client.post("/eval-suites", json=_posted_suite(version=1), headers=auth_header("alice")).status_code == 400
        )
        run.assert_not_called()


@pytest.fixture
def studio_queue(studio_db):
    agent_os = AgentOS(id=TEST_OS_ID, db=studio_db, telemetry=False)
    app = agent_os.get_app()
    store = InMemoryQueueStore()
    app.state.queue_worker = SimpleNamespace(store=store, config=QueueConfig(durable=True))
    return TestClient(app), store, agent_os


@pytest.mark.parametrize("edit", [False, True])
def test_queued_posted_suite_pins_target_and_refuses_changed_draft(studio_db, studio_queue, edit):
    from agno.exceptions import EvalError

    client, store, agent_os = studio_queue
    response = client.post("/eval-suites?background=true", json=_posted_suite(version=2 if edit else None))
    assert response.status_code == 202, response.text
    run_id = response.json()["id"]
    job = asyncio.run(store.get_job(run_id))
    with patch.object(Agent, "arun", autospec=True, side_effect=_tool_run) as run:
        execution = arun_queued_eval_suite(agent_os.dbs, None, None, None, job, _holds_lease, agent_os=agent_os)
        if edit:
            studio_db.upsert_config(
                component_id="assistant", config={"instructions": "Edited"}, stage="draft", version=2
            )
            with pytest.raises(EvalError, match="changed"):
                asyncio.run(execution)
            run.assert_not_called()
        else:
            studio_db.upsert_config(component_id="assistant", config={"instructions": "Third"}, stage="published")
            assert asyncio.run(execution) is True
            assert run.call_args.args[0].instructions == "First"
            assert run.call_args.kwargs["metadata"] == {"agno_component_version": 1}
            persisted = client.get(f"/eval-runs/{run_id}").json()
            assert persisted["eval_data"]["manifest"]["target"]["version"] == 1


def test_compare_code_to_exact_studio_version_after_a_later_publish(studio_db):
    code = Agent(id="source", name="Source")
    agent_os = AgentOS(id=TEST_OS_ID, db=studio_db, agents=[code], telemetry=False)
    client = TestClient(agent_os.get_app())
    studio_db.upsert_config(component_id="assistant", config={"instructions": "Third"}, stage="published")
    original = _posted_suite()
    for case in original["cases"]:
        case["agent_id"] = code.id
    with patch.object(Agent, "arun", autospec=True, side_effect=_tool_run) as run:
        baseline = client.post("/eval-suites", json=original)
        assert baseline.status_code == 200, baseline.text
        candidate = client.post("/eval-suites", json=_posted_suite(version=1))
        assert candidate.status_code == 200, candidate.text
        assert run.call_args.args[0].instructions == "First"
    result = client.get(
        f"/eval-runs/{candidate.json()['id']}/comparison", params={"baseline_run_id": baseline.json()["id"]}
    )
    assert result.status_code == 200, result.text
    assert result.json()["baseline_target"]["agent_id"] == "source"
    assert result.json()["baseline_target"]["version"] is None
    assert result.json()["candidate_target"]["version"] == 1
    assert studio_db.get_component("assistant")["current_version"] == 3


def test_draft_only_team_requires_explicit_version_and_correct_kind(studio_db):
    from agno.db.base import ComponentType

    studio_db.upsert_component(component_id="desk", component_type=ComponentType.TEAM)
    studio_db.upsert_config(component_id="desk", config={"members": [], "instructions": "Triage"}, stage="draft")
    agent_os = AgentOS(id=TEST_OS_ID, db=studio_db, telemetry=False)
    client = TestClient(agent_os.get_app())
    case = {"name": "lookup", "input": "10 times 5", "expected_tool_calls": ["multiply"]}
    body = _posted_suite(cases=[{**case, "team_id": "desk"}])
    with patch.object(Team, "arun", autospec=True, side_effect=_tool_run) as run:
        assert client.post("/eval-suites", json=body).status_code == 404
        wrong = _posted_suite(cases=[{**case, "agent_id": "desk"}], version=1)
        assert client.post("/eval-suites", json=wrong).status_code == 404
        run.assert_not_called()
        draft = client.post("/eval-suites", json={**body, "version": 1})
        assert draft.status_code == 200, draft.text
        assert draft.json()["eval_data"]["summary"]["status"] == "PASS"
        assert run.call_args.args[0].instructions == "Triage"


def test_queued_studio_target_rechecks_run_access(studio_queue):
    from agno.exceptions import InputCheckError
    from agno.os.auth import _default_authorization_provider
    from agno.os.authz.provider import AuthorizationContext
    from agno.run.authorization import RunAuthorization, authorization_scope

    client, store, agent_os = studio_queue
    response = client.post("/eval-suites?background=true", json=_posted_suite(version=1))
    job = asyncio.run(store.get_job(response.json()["id"]))
    authority = RunAuthorization(_default_authorization_provider(), AuthorizationContext(scopes=["evals:write"]))
    with authorization_scope(lambda: authority), patch.object(Agent, "arun") as run:
        with pytest.raises(InputCheckError, match="agents:assistant:run") as denied:
            asyncio.run(arun_queued_eval_suite(agent_os.dbs, None, None, None, job, _holds_lease, agent_os=agent_os))
        assert QueueWorker._is_permanent_failure(denied.value)
        run.assert_not_called()


def test_posted_comparison_matches_conversations_by_group(studio_db):
    client = TestClient(AgentOS(db=studio_db, telemetry=False).get_app())

    def submit(version, first, second):
        body = _posted_suite(version=version)
        body["cases"][0]["session_id"] = first
        body["cases"][1]["session_id"] = second
        return client.post("/eval-suites", json=body).json()["id"]

    with patch.object(Agent, "arun", side_effect=_tool_run):
        baseline = submit(1, "before", "before")
        candidate = submit(2, "after", "after")
        reused = submit(2, "before", "before")
        split = submit(2, "one", "two")
    params = {"baseline_run_id": baseline}
    result = client.get(f"/eval-runs/{candidate}/comparison", params=params)
    assert result.status_code == 200, result.text
    assert result.json()["summary"]["comparable"] == 2
    assert client.get(f"/eval-runs/{reused}/comparison", params=params).status_code == 400
    assert client.get(f"/eval-runs/{split}/comparison", params=params).status_code == 400


@pytest.mark.parametrize("case_name", [None, "multiplies"])
def test_compare_pre_versioned_posted_run(studio_db, case_name):
    code = Agent(id="source", name="Source")
    client = TestClient(AgentOS(agents=[code], db=studio_db, telemetry=False).get_app())
    body = _posted_suite(case_name=case_name)
    for case in body["cases"]:
        case["agent_id"] = code.id
    with patch.object(Agent, "arun", side_effect=_tool_run):
        original = client.post("/eval-suites", json=body).json()
        current = client.post("/eval-suites", json=_posted_suite(version=1, case_name=case_name)).json()
    # Old posted runs only stored a manifest when sampled.
    legacy = studio_db.get_eval_run(original["id"])
    legacy.eval_input.pop("version")
    legacy.eval_data.pop("manifest")
    if case_name:
        legacy.eval_data["manifest"] = {"sampled": True}
    legacy.run_id = "legacy"
    studio_db.create_eval_run(legacy)
    result = client.get(f"/eval-runs/{current['id']}/comparison", params={"baseline_run_id": "legacy"})
    assert result.status_code == 200, result.text
    assert result.json()["baseline_target"] == {"agent_id": "source", "team_id": None, "version": None, "stage": None}
    assert result.json()["summary"]["comparable"] == (1 if case_name else 2)
    assert result.json()["summary"]["sampled"] == bool(case_name)


def test_unpinned_retry_after_publish_returns_original_version(studio_db, studio_queue):
    client, store, _ = studio_queue
    headers = {"Idempotency-Key": "same-submission"}
    path = "/eval-suites?background=true"
    first = client.post(path, json=_posted_suite(), headers=headers)
    assert first.status_code == 202
    studio_db.upsert_config(component_id="assistant", config={"instructions": "Third"}, stage="published")
    retry = client.post(path, json=_posted_suite(), headers=headers)
    assert retry.status_code == 202, retry.text
    assert retry.json()["id"] == first.json()["id"]
    assert retry.json()["eval_input"]["version"] == 1
    for change in ({"version": 1}, {"version": 3}, {"case_name": "adds"}):
        assert client.post(path, json=_posted_suite(**change), headers=headers).status_code == 409
    assert len(store._jobs) == 1


@pytest.mark.parametrize("linked, publish_again", [(False, False), (False, True), (True, True)])
def test_queued_team_member_with_late_publish(studio_db, studio_queue, linked, publish_again):
    """Studio leaves a draft-only member unlinked until the team is edited."""
    from agno.exceptions import EvalError

    client, store, agent_os = studio_queue
    member = Agent(id="helper", instructions="First")
    member.save(db=studio_db, stage="published" if linked else "draft")
    response = client.post(
        "/components",
        json={
            "name": "Desk",
            "component_id": "desk",
            "component_type": "team",
            "config": {"members": [{"type": "agent", "agent_id": "helper"}]},
            "stage": "published",
        },
    )
    assert response.status_code == 201, response.text
    assert bool(studio_db.get_links("desk", 1)) == linked
    if not linked:
        member.save(db=studio_db, stage="published")
    case = {"name": "lookup", "input": "10 times 5", "expected_tool_calls": ["multiply"], "team_id": "desk"}
    response = client.post("/eval-suites?background=true", json=_posted_suite(version=1, cases=[case]))
    assert response.status_code == 202, response.text
    job = asyncio.run(store.get_job(response.json()["id"]))
    if publish_again:
        # Even publishing identical instructions moves the version a floating member resolves to.
        member.save(db=studio_db, stage="published")
    with patch.object(Team, "arun", autospec=True, side_effect=_tool_run) as run:
        execution = arun_queued_eval_suite(agent_os.dbs, None, None, None, job, _holds_lease, agent_os=agent_os)
        if not linked and publish_again:
            with pytest.raises(EvalError, match="changed"):
                asyncio.run(execution)
            run.assert_not_called()
        else:
            assert asyncio.run(execution) is True
            assert run.call_args.args[0].members[0]._version == (1 if linked else 2)


def test_posted_comparison_checks_effective_sessions(studio_db):
    app = AgentOS(db=studio_db, telemetry=False).get_app()

    @app.middleware("http")
    async def override_session(request, call_next):
        if "session" in request.headers:
            request.state.session_id = request.headers["session"]
        return await call_next(request)

    client = TestClient(app)

    def submit(version, override=None):
        headers = {"session": override} if override else {}
        result = client.post("/eval-suites", json=_posted_suite(version=version), headers=headers)
        assert result.status_code == 200, result.text
        return result.json()["id"]

    with patch.object(Agent, "arun", side_effect=_tool_run):
        baseline = submit(1, "conversation")
        reused = submit(2, "conversation")
        split = submit(2)
        fresh = submit(2, "another")
    params = {"baseline_run_id": baseline}
    assert client.get(f"/eval-runs/{fresh}/comparison", params=params).status_code == 200
    assert client.get(f"/eval-runs/{reused}/comparison", params=params).status_code == 400
    assert client.get(f"/eval-runs/{split}/comparison", params=params).status_code == 400
    assert client.get(f"/eval-runs/{baseline}/comparison", params={"baseline_run_id": split}).status_code == 400

    def report(run_id):
        return studio_db.get_eval_run(run_id).eval_data

    assert compare_saved(report(fresh), report(baseline)).summary.comparable == 2
    with pytest.raises(ValueError, match="fresh session"):
        compare_saved(report(reused), report(baseline))
    with pytest.raises(ValueError, match="group the same turns"):
        compare_saved(report(split), report(baseline))


def test_offline_posted_comparison_refuses_changed_checks(studio_db):
    client = TestClient(AgentOS(db=studio_db, telemetry=False).get_app())
    body = _posted_suite(version=2)
    body["cases"][0]["expected_tool_calls"] = ["other"]
    with patch.object(Agent, "arun", side_effect=_tool_run):
        before = client.post("/eval-suites", json=_posted_suite(version=1)).raise_for_status().json()
        after = client.post("/eval-suites", json=body).raise_for_status().json()
    result = client.get(f"/eval-runs/{after['id']}/comparison", params={"baseline_run_id": before["id"]})
    assert result.status_code == 400
    with pytest.raises(ValueError, match="matching posted cases"):
        compare_saved(after["eval_data"], before["eval_data"])


@pytest.mark.asyncio
@pytest.mark.parametrize("queued", [False, True])
async def test_versioned_target_in_memory_sqlite(queued):
    import httpx

    from agno.db.base import ComponentType

    db = SqliteDb(db_url="sqlite:///:memory:")
    db.upsert_component(component_id="assistant", component_type=ComponentType.AGENT)
    db.upsert_config(component_id="assistant", config={"instructions": "First"}, stage="published")
    server = AgentOS(db=db, telemetry=False)
    app = server.get_app()
    if queued:
        store = InMemoryQueueStore()
        app.state.queue_worker = SimpleNamespace(store=store, config=QueueConfig(durable=True))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        with patch.object(Agent, "arun", autospec=True, side_effect=_tool_run) as run:
            result = await client.post("/eval-suites", params={"background": queued}, json=_posted_suite(version=1))
            assert result.status_code == (202 if queued else 200), result.text
            if queued:
                job = await store.get_job(result.json()["id"])
                assert await arun_queued_eval_suite(server.dbs, None, None, None, job, _holds_lease, agent_os=server)
            assert run.call_args.args[0]._version == 1


def test_legacy_code_retry_with_no_version(queued):
    path = "/eval-suites?background=true"
    headers = {"Idempotency-Key": "legacy-code"}
    first = queued.client.post(path, json=_posted_suite(), headers=headers)
    assert first.status_code == 202
    run_id = first.json()["id"]
    # A ticket from before version support has neither version field.
    payload = queued.store._jobs[run_id]["payload"]
    payload["record"]["eval_input"].pop("version")
    payload["suite"].pop("version")
    retry = queued.client.post(path, json=_posted_suite(), headers=headers)
    assert retry.status_code == 202, retry.text
    assert retry.json()["id"] == run_id
    assert queued.client.post(path, json=_posted_suite(case_name="adds"), headers=headers).status_code == 409


@pytest.mark.parametrize("change", ["none", "edit", "repin"])
def test_queued_team_checks_nested_member_pins(studio_db, studio_queue, change):
    from agno.exceptions import EvalError

    client, store, agent_os = studio_queue
    member = Agent(id="helper", instructions="First")
    nested = Team(id="nested", members=[member])
    team = Team(id="desk", members=[nested])
    version = team.save(db=studio_db, stage="draft")
    case = {"name": "lookup", "input": "10 times 5", "expected_tool_calls": ["multiply"], "team_id": "desk"}
    response = client.post("/eval-suites?background=true", json=_posted_suite(version=version, cases=[case]))
    assert response.status_code == 202, response.text
    job = asyncio.run(store.get_job(response.json()["id"]))
    if change == "edit":
        studio_db.upsert_config(component_id="helper", version=1, config={"instructions": "Edited"})
    elif change == "repin":
        new_version = member.save(db=studio_db, stage="draft")
        link = studio_db.get_links("nested", 1)[0]
        studio_db.upsert_config(component_id="nested", version=1, links=[{**link, "child_version": new_version}])
    with patch.object(Team, "arun", autospec=True, side_effect=_tool_run) as run:
        execution = arun_queued_eval_suite(agent_os.dbs, None, None, None, job, _holds_lease, agent_os=agent_os)
        if change == "none":
            assert asyncio.run(execution) is True
            assert run.call_args.args[0].members[0].members[0].instructions == "First"
        else:
            with pytest.raises(EvalError, match="changed"):
                asyncio.run(execution)
            run.assert_not_called()


def test_saved_comparison_across_rename_keeps_the_pre_versioned_suite_id(db):
    client = TestClient(AgentOS(db=db, telemetry=False).get_app())
    # A saved run from before versioned targets has cases but no version key.
    # Its manifest already identifies the suite by ID, independently of its display name.
    for revision, name in [(1, "Orders"), (2, "Renamed")]:
        inputs = {
            "suite_id": "stable",
            "suite_revision": revision,
            "name": name,
            "cases": [{"name": "lookup"}, {"name": "next"}],
        }
        if revision == 2:
            inputs["version"] = 3
        db.create_eval_run(
            EvalRunRecord(
                run_id=str(revision),
                eval_type=EvalType.SUITE,
                eval_input=inputs,
                eval_data={
                    "manifest": {
                        "suite_id": "stable",
                        "cases": ["lookup", "next"],
                        "suite_revision": revision,
                        "case_fingerprints": {"lookup": "same", "next": str(revision)},
                    },
                    "summary": {"status": "PASS", "total": 2},
                    "cases": [
                        {"name": "lookup", "passed": True, "session_id": str(revision)},
                        {
                            "name": "next",
                            "question": name,
                            "passed": True,
                            "session_id": "1" if revision == 1 else "separate",
                        },
                    ],
                },
            )
        )
    comparison = client.get("/eval-runs/2/comparison", params={"baseline_run_id": "1"}).raise_for_status().json()
    assert comparison["suite_id"] == "stable"
    assert comparison["summary"]["counts"] == {"unchanged": 1, "changed": 1}
