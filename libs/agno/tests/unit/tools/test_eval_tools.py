"""EvalTools uses the saved suite catalog and the caller's authority."""

import asyncio
import json
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.os import AgentOS, OSManager
from agno.os.authz.provider import AuthorizationContext
from agno.os.authz.scope_provider import ScopeAuthorizationProvider
from agno.run import RunContext
from agno.run.authorization import RunAuthorization
from agno.tools.eval import EvalTools
from agno.tools.input_required import ToolInputRequired, ToolResume, tool_resume

CASES = [{"name": "lookup", "input": "Find the guide", "expected_tool_calls": ["lookup"]}]
GRANTS = ["evals:read", "evals:write", "agents:docs:run"]


def lookup() -> str:
    return "The guide"


class LocalModel(Model):
    def invoke(self, messages, **kwargs):
        if messages[-1].role == "tool":
            return ModelResponse(role="assistant", content=messages[-1].content)
        return ModelResponse(
            role="assistant",
            tool_calls=[{"id": "a", "type": "function", "function": {"name": "lookup", "arguments": "{}"}}],
        )

    async def ainvoke(self, **kwargs):
        return self.invoke(**kwargs)

    def invoke_stream(self, **kwargs):
        yield self.invoke(**kwargs)

    async def ainvoke_stream(self, **kwargs):
        yield self.invoke(**kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response, **kwargs):
        return response


def actor(user="alice", grants=None):
    auth = RunAuthorization(
        provider=ScopeAuthorizationProvider(),
        context=AuthorizationContext(principal_id=user, scopes=GRANTS if grants is None else grants),
    )
    return RunContext(run_id="r", session_id="chat", user_id=user, authorization=auth)


@pytest.fixture(params=["sqlite", "postgres"])
def server(request, tmp_path):
    if request.param == "postgres":
        pytest.importorskip("psycopg")
        from sqlalchemy.exc import OperationalError

        from agno.db.postgres import PostgresDb

        url = os.getenv("TEST_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
        db = PostgresDb(db_url=url, db_schema="evaltools_" + uuid4().hex)
        try:
            with db.db_engine.connect():
                pass
        except OperationalError:
            if "TEST_DB_URL" in os.environ or os.getenv("CI"):
                raise
            pytest.skip("Local PostgreSQL is not running")
    else:
        db = SqliteDb(db_file=str(tmp_path / "evals.db"))
    model = LocalModel(id="offline", provider="local")
    docs = Agent(id="docs", db=db, model=model, tools=[lookup], telemetry=False)
    service = AgentOS(
        db=db,
        agents=[docs],
        id="app",
        telemetry=False,
        goals=False,
        user_isolation=True,
        manager=OSManager(model=model, manage_evals=True, access_docs=False),
    )
    with TestClient(service.get_app()):
        yield service
    if request.param == "postgres":
        from sqlalchemy.schema import DropSchema

        with db.db_engine.begin() as conn:
            conn.execute(DropSchema(db.db_schema, cascade=True))
        db.close()


def test_tool_surface_and_parity(server):
    builder = next(m for m in server.manager.members if m.id == "platform-builder")
    assert not any(isinstance(t, EvalTools) for t in server.manager.tools)
    tools = next(t for t in builder.tools if isinstance(t, EvalTools))
    assert set(tools.functions) == set(tools.async_functions) == {"get_evals", "save_eval_suite", "run_eval_suite"}
    for name, fn in tools.functions.items():
        fn.process_entrypoint()
        other = tools.async_functions[name]
        other.process_entrypoint()
        assert fn.parameters == other.parameters
        assert "_agno_run_context" not in str(fn.parameters)
        if name == "run_eval_suite":
            assert {"tag", "case_name"} <= fn.parameters["properties"].keys()
    assert "team_id" in tools.functions["get_evals"].parameters["properties"]


def test_opt_in_only(tmp_path):
    model = LocalModel(id="offline", provider="local")
    app = AgentOS(
        db=SqliteDb(db_file=str(tmp_path / "opt.db")), goals=False, manager=OSManager(model=model, access_docs=False)
    )
    builder = next(m for m in app.manager.members if m.id == "platform-builder")
    assert not any(isinstance(t, EvalTools) for t in builder.tools)


def test_save_update_discover_and_scope(server):
    tools = EvalTools(server)
    ctx = actor()
    saved = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))
    assert saved["ok"], saved
    assert saved["status"] == "saved" and saved["publication_required"] is False
    sid = saved["suite_id"]
    assert json.loads(tools.get_evals(_agno_run_context=ctx))["suites"][0]["id"] == sid
    assert not json.loads(tools.get_evals(suite_id=sid, _agno_run_context=actor("bob")))["ok"]
    assert not json.loads(tools.save_eval_suite("Wrong", CASES, sid, 1, actor("bob")))["ok"]
    assert json.loads(tools.save_eval_suite("New", CASES, sid, 1, ctx))["revision"] == 2
    assert not json.loads(tools.save_eval_suite("Stale", CASES, sid, 1, ctx))["ok"]
    assert not json.loads(tools.save_eval_suite("Stale", CASES, sid, None, ctx))["ok"]
    assert not json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))["ok"]
    assert not json.loads(
        tools.save_eval_suite("Unsafe", [{**CASES[0], "session_id": "private"}], _agno_run_context=ctx)
    )["ok"]


@pytest.mark.asyncio
async def test_run_inspect_compare_and_refuse_invalid_baseline(server):
    tools = EvalTools(server)
    ctx = actor()
    saved = json.loads(await tools.asave_eval_suite("Guide", CASES, _agno_run_context=ctx))
    sid = saved["suite_id"]

    async def run(revision=1, **kwargs):
        return json.loads(await tools.arun_eval_suite(sid, revision, agent_id="docs", _agno_run_context=ctx, **kwargs))

    baseline = await run()
    assert baseline["ok"] and baseline["summary"]["passed"] == 1, baseline
    assert "output" not in baseline["cases"][0]
    assert baseline["cases"][0]["allow_additional_tool_calls"] is True
    assert baseline["cases"][0]["expected_tool_calls"] == baseline["cases"][0]["tools_called"] == ["lookup"]
    candidate = await run(compare_with=baseline["run_id"])
    assert candidate["comparison"]["cases"][0]["outcome"] == "unchanged"
    detail = json.loads(
        await tools.aget_evals(run_id=candidate["run_id"], compare_with=baseline["run_id"], _agno_run_context=ctx)
    )
    assert detail["cases"][0]["output"] == "The guide"
    assert detail["cases"][0]["allow_additional_tool_calls"] is True
    assert not json.loads(await tools.aget_evals(run_id=candidate["run_id"], _agno_run_context=actor("bob")))["ok"]
    assert json.loads(await tools.aget_evals(agent_id="docs", _agno_run_context=ctx))["total"] == 2
    assert not (await run(version=42))["ok"]
    other = json.loads(await tools.asave_eval_suite("Other", CASES, _agno_run_context=ctx))
    other_run = json.loads(await tools.arun_eval_suite(other["suite_id"], 1, "docs", _agno_run_context=ctx))
    assert not (await run(compare_with=other_run["run_id"]))["ok"]
    expanded = [*CASES, {**CASES[0], "name": "new"}]
    assert json.loads(await tools.asave_eval_suite("Updated", expanded, sid, 1, ctx))["ok"]
    assert not (await run(1, compare_with=baseline["run_id"]))["ok"]
    edited = await run(2, compare_with=baseline["run_id"])
    assert edited["comparison"]["summary"]["counts"] == {"unchanged": 1, "added": 1}
    reopened = json.loads(
        await tools.aget_evals(run_id=edited["run_id"], compare_with=baseline["run_id"], _agno_run_context=ctx)
    )
    assert reopened["comparison"] == edited["comparison"]
    assert json.loads(await tools.aget_evals(suite_id=sid, _agno_run_context=ctx))["total"] == 3


def test_large_suite_selection_counts_setup_turns(server):
    tools = EvalTools(server)
    ctx = actor()
    cases = [{**CASES[0], "name": str(i)} for i in range(21)]
    cases[0].update(conversation="orders")
    cases[20].update(conversation="orders", tags=["smoke"])
    sid = json.loads(tools.save_eval_suite("Large suite", cases, _agno_run_context=ctx))["suite_id"]
    assert not json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))["ok"]
    limited = EvalTools(server, max_cases=1)
    assert not json.loads(limited.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx, case_name="20"))["ok"]
    assert json.loads(tools.get_evals(suite_id=sid, _agno_run_context=ctx))["total"] == 0
    sample = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx, tag="smoke"))
    assert [c["name"] for c in sample["cases"]] == ["0", "20"]
    single = json.loads(limited.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx, case_name="5"))
    assert [c["name"] for c in single["cases"]] == ["5"]


async def approved_edit(tools, *args):
    with pytest.raises(ToolInputRequired) as pause:
        await tools.asave_eval_suite(*args)
    token = tool_resume.set(ToolResume(pause.value.resume_state, {"approve_eval_edit": True}))
    try:
        return json.loads(await tools.asave_eval_suite(*args))
    finally:
        tool_resume.reset(token)


def test_run_filters_and_routing_policy_come_from_the_run_snapshot(server):
    tools = EvalTools(server)
    ctx = actor()
    strict = [{**CASES[0], "allow_additional_tool_calls": False}]
    sid = json.loads(tools.save_eval_suite("Routing", strict, _agno_run_context=ctx))["suite_id"]
    run = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
    assert run["cases"][0]["allow_additional_tool_calls"] is False
    assert asyncio.run(approved_edit(tools, "Routing", CASES, sid, 1, ctx))["ok"]
    revised = json.loads(tools.run_eval_suite(sid, 2, "docs", compare_with=run["run_id"], _agno_run_context=ctx))
    assert revised["comparison"]["cases"][0]["outcome"] == "changed"

    def lookup_run(suite, agent):
        return json.loads(tools.get_evals(suite_id=suite, agent_id=agent, run_id=run["run_id"], _agno_run_context=ctx))

    detail = lookup_run(sid, "docs")
    assert detail["revision"] == 1
    assert detail["cases"][0]["allow_additional_tool_calls"] is False
    for mismatch in [lookup_run("other", "docs"), lookup_run(sid, "other")]:
        assert not mismatch["ok"] and "cases" not in mismatch


def test_permissions_and_limit_precede_execution(server):
    tools = EvalTools(server)
    ctx = actor()
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
    for grant in GRANTS:
        with pytest.raises(PermissionError):
            tools.run_eval_suite(sid, 1, "docs", _agno_run_context=actor(grants=[g for g in GRANTS if g != grant]))
    with pytest.raises(PermissionError):
        tools.get_evals(_agno_run_context=actor(grants=[]))
    with pytest.raises(PermissionError):
        tools.save_eval_suite("Denied", CASES, _agno_run_context=actor(grants=[]))
    assert not json.loads(EvalTools(server, max_cases=0).run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))["ok"]
    assert json.loads(tools.get_evals(suite_id=sid, _agno_run_context=ctx))["total"] == 0


def test_inspection_keeps_the_original_question_and_reason_after_edit(server):
    tools = EvalTools(server)
    ctx = actor()
    failing = [{**CASES[0], "expected_tool_calls": ["different_tool"]}]
    sid = json.loads(tools.save_eval_suite("Guide", failing, _agno_run_context=ctx))["suite_id"]
    run = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
    assert run["summary"]["failed"] == 1
    edited = [{**CASES[0], "input": "Changed the question"}]
    assert asyncio.run(approved_edit(tools, "Changed", edited, sid, 1, ctx))["revision"] == 2
    detail = json.loads(tools.get_evals(run_id=run["run_id"], _agno_run_context=ctx))
    assert detail["cases"][0]["question"] == "Find the guide"
    assert detail["cases"][0]["expected_tool_calls"] == ["different_tool"]
    assert detail["cases"][0]["tools_called"] == ["lookup"]
    assert "different_tool" in detail["cases"][0]["reason"]


@pytest.mark.parametrize("claim", ["session_id", "bound_chat"])
def test_bound_session_cannot_start_fresh_eval_sessions(server, claim):
    from agno.os.middleware.jwt import JWTValidator

    tools = EvalTools(server)
    ctx = actor()
    server._manager_app.state.jwt_validator = JWTValidator(
        verification_keys=["local-fixture-key-of-at-least-32-bytes"], algorithm="HS256", session_id_claim=claim
    )
    ctx.authorization.context.claims[claim] = "chat"
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
    with pytest.raises(PermissionError, match="fresh sessions"):
        tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx)
    assert json.loads(tools.get_evals(suite_id=sid, _agno_run_context=ctx))["total"] == 0


def test_report_survives_a_failed_write(server, monkeypatch):
    tools = EvalTools(server)
    ctx = actor()
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]

    def fail(record):
        raise RuntimeError("temporary write failure")

    monkeypatch.setattr(server.db, "create_eval_run", fail)
    run = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
    assert run["ok"] and run["summary"]["passed"] == 1
    assert "Do not retry" in run["warning"]


def test_only_configured_claims_reach_cases(server, monkeypatch):
    from starlette.middleware import Middleware

    from agno.os.middleware.jwt import JWTMiddleware

    monkeypatch.setattr(
        server._manager_app,
        "user_middleware",
        [Middleware(JWTMiddleware, dependencies_claims=["tenant"], session_state_claims=["org"])],
    )
    tools = EvalTools(server)
    ctx = actor()
    ctx.authorization.context.claims.update(tenant="A", org="B", extra="ignored")
    ctx.dependencies = {"tenant": "user supplied"}
    captured = []
    from agno.os.routers.evals import evals

    original = evals.arun_cases

    async def capture(cases, **kwargs):
        captured.extend(cases)
        return await original(cases, **kwargs)

    monkeypatch.setattr(evals, "arun_cases", capture)
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
    assert json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))["ok"]
    assert captured[0].dependencies == {"tenant": "A"}
    assert captured[0].session_state == {"org": "B"}


def test_numeric_scores_are_visible_even_when_both_pass(server, monkeypatch):
    from types import SimpleNamespace

    from agno.eval.agent_as_judge import AgentAsJudgeEval

    scores = iter([10, 7])

    async def judge(*args, **kwargs):
        return SimpleNamespace(results=[SimpleNamespace(passed=True, score=next(scores), reason="OK")])

    monkeypatch.setattr(AgentAsJudgeEval, "arun", judge)
    tools = EvalTools(server)
    ctx = actor()
    cases = [{"name": "quality", "input": "Look it up", "criteria": "Give the guide", "judge_mode": "numeric"}]
    sid = json.loads(tools.save_eval_suite("Quality", cases, _agno_run_context=ctx))["suite_id"]
    before = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
    after = json.loads(tools.run_eval_suite(sid, 1, "docs", compare_with=before["run_id"], _agno_run_context=ctx))
    assert after["comparison"]["cases"] == [
        {"name": "quality", "outcome": "unchanged", "baseline_score": 10, "candidate_score": 7}
    ]
    assert before["cases"][0]["judge_score"] == 10
    detail = json.loads(tools.get_evals(run_id=after["run_id"], _agno_run_context=ctx))
    assert detail["cases"][0]["judge_score"] == 7


@pytest.mark.asyncio
async def test_local_unauthenticated_preview_matches_api(tmp_path):
    from agno.os.utils import adraft_preview_identity

    server = AgentOS(db=SqliteDb(db_file=str(tmp_path / "local.db")), authorization=False, goals=False, telemetry=False)
    tools = EvalTools(server)
    caller = await tools._access(None, "POST", "/saved-eval-suites/test/runs", "read", "write")
    assert await adraft_preview_identity(caller.request) == (None, True)
    other = await tools._access(
        RunContext(run_id="r", session_id="s", user_id="bob"), "POST", "/saved-eval-suites/test/runs", "read", "write"
    )
    assert await adraft_preview_identity(other.request) == ("bob", False)


@pytest.mark.parametrize("background", [False, True])
def test_authenticated_chat_without_rbac_preserves_middleware_overrides(tmp_path, monkeypatch, background):
    from queue import Queue

    import jwt

    from agno.job_queue.config import QueueConfig
    from agno.job_queue.store import InMemoryQueueStore
    from agno.os.middleware.jwt import JWTMiddleware
    from agno.os.routers.evals import evals

    replies = Queue()

    class Chat(LocalModel):
        def invoke(self, messages, **kwargs):
            tools = {f["function"]["name"] for f in kwargs.get("tools", [])}
            if messages[-1].role == "tool":
                if "run_eval_suite" in tools:
                    replies.put(messages[-1].content)
                return ModelResponse(role="assistant", content=messages[-1].content)
            if "run_eval_suite" in tools:
                name, args = "run_eval_suite", {"suite_id": sid, "revision": 1, "agent_id": "docs"}
            else:
                name, args = "delegate_task_to_member", {"member_id": "platform-builder", "task": "Run Guide"}
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {"id": uuid4().hex, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                ],
            )

    db = SqliteDb(db_file=str(tmp_path / "tenant.db"))
    model = LocalModel(id="local", provider="local")
    server = AgentOS(
        id="test",
        db=db,
        agents=[Agent(id="docs", db=db, model=model, tools=[lookup])],
        authorization=False,
        manager=OSManager(manage_evals=True, access_docs=False, model=Chat(id="chat", provider="local")),
        queue=QueueConfig(durable=True, db=InMemoryQueueStore()),
        goals=False,
        telemetry=False,
    )
    builder = next(m for m in server.manager.members if m.id == "platform-builder")
    builder.model = Chat(id="builder", provider="local")
    app = server.get_app()
    secret = "a-test-key-long-enough-for-hs256"
    app.add_middleware(
        JWTMiddleware,
        verification_keys=[secret],
        algorithm="HS256",
        authorization=False,
        dependencies_claims=["org"],
        session_state_claims=["tenant"],
        session_id_claim="bound",
    )
    tools = EvalTools(server)
    ctx = RunContext(run_id="r", session_id="chat", user_id="alice")
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
    seen = []
    original = evals.arun_cases

    async def capture(cases, **kwargs):
        seen.extend(cases)
        return await original(cases, **kwargs)

    monkeypatch.setattr(evals, "arun_cases", capture)

    def headers(**extra):
        token = jwt.encode(
            {"sub": "alice", "org": "one", "tenant": "A", "aud": "test", **extra}, secret, algorithm="HS256"
        )
        return {"Authorization": "Bearer " + token}

    with TestClient(app) as client:

        def run(**claims):
            response = client.post(
                "/teams/superagent/runs",
                data={"message": "Run Guide", "stream": "false", "background": str(background).lower()},
                headers=headers(**claims),
            )
            assert response.status_code == (202 if background else 200), response.text[:250]
            return replies.get(timeout=8)

        assert "fresh sessions" in run(bound="chat")
        assert not seen
        result = json.loads(run())
        assert result.get("ok"), result
        assert seen[0].dependencies == {"org": "one"}
        assert seen[0].session_state == {"tenant": "A"}


@pytest.mark.parametrize("user", [None, "other"])
def test_eval_refuses_to_drop_verified_tenant_overrides(tmp_path, user):
    from agno.os.authz.run_context import _job_overrides

    db = SqliteDb(db_file=str(tmp_path / "tenant.db"))
    server = AgentOS(db=db, goals=False, telemetry=False, authorization=False)
    ctx = RunContext(run_id="r", session_id="chat", user_id="alice")
    tools = EvalTools(server)
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
    values = {"dependencies": {"org": "one"}, "session_state": {"tenant": "A"}}
    with _job_overrides({"_agno_request_overrides": {"user_id": user, "values": values}}):
        with pytest.raises(PermissionError, match="identity"):
            tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx)


@pytest.mark.parametrize("base_app", [False, True])
def test_standalone_tools_use_the_app_with_manual_isolation(tmp_path, monkeypatch, base_app):
    import asyncio

    from fastapi import FastAPI

    from agno.os.middleware.jwt import JWTMiddleware

    server = AgentOS(
        db=SqliteDb(db_file=str(tmp_path / "standalone.db")),
        manager=False,
        telemetry=False,
        base_app=FastAPI() if base_app else None,
    )
    tools = EvalTools(server)
    app = server.get_app()
    app.add_middleware(
        JWTMiddleware,
        verification_keys=["local-fixture-key-of-at-least-32-bytes"],
        algorithm="HS256",
        authorization=False,
        user_isolation=True,
    )
    # Building another app before startup must not select its middleware when we serve the first.
    server.get_app()
    alice = RunContext(run_id="a", session_id="a", user_id="alice")
    bob = RunContext(run_id="b", session_id="b", user_id="bob")
    with TestClient(app):
        server.get_app()
        monkeypatch.setattr(server, "get_app", lambda: pytest.fail("Rebuilt the served app"))
        assert server.get_routes()
        sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=alice))["suite_id"]
        assert json.loads(tools.get_evals(suite_id=sid, _agno_run_context=alice))["ok"]
        assert not json.loads(tools.get_evals(suite_id=sid, _agno_run_context=bob))["ok"]
        assert json.loads(tools.get_evals(_agno_run_context=bob))["total"] == 0
        assert json.loads(asyncio.run(tools.aget_evals(_agno_run_context=bob)))["total"] == 0


def test_sync_and_rest_evaluations_share_the_serving_loop(tmp_path, monkeypatch):
    import asyncio

    loops = []

    async def stream(self, **kwargs):
        loops.append(asyncio.get_running_loop())
        yield self.invoke(**kwargs)

    monkeypatch.setattr(LocalModel, "ainvoke_stream", stream)
    model = LocalModel(id="offline", provider="local")
    server = AgentOS(
        db=SqliteDb(db_file=str(tmp_path / "mixed.db")),
        agents=[Agent(id="docs", model=model, tools=[lookup], telemetry=False)],
        manager=False,
        telemetry=False,
    )
    tools = EvalTools(server)
    ctx = RunContext(run_id="r", session_id="chat")
    with TestClient(server.get_app()) as client:
        sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
        first = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
        response = client.post(f"/saved-eval-suites/{sid}/runs", json={"agent_id": "docs", "revision": 1})
        assert response.status_code == 200, response.text
        assert response.json()["eval_data"]["summary"]["passed"] == 1
        second = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
        assert first["summary"]["passed"] == second["summary"]["passed"] == 1
        assert len(loops) >= 3 and len(set(loops)) == 1


def test_sync_tools_share_the_rest_asyncpg_pool():
    if not os.getenv("TEST_DB_URL"):
        pytest.skip("Set TEST_DB_URL for async Postgres")
    pytest.importorskip("asyncpg")
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.schema import DropSchema

    from agno.db.postgres import AsyncPostgresDb

    url = make_url(os.environ["TEST_DB_URL"]).set(drivername="postgresql+asyncpg")
    # Reuse the connection opened by REST so a second event loop cannot go unnoticed.
    engine = create_async_engine(url, pool_size=1, max_overflow=0)
    db = AsyncPostgresDb(db_engine=engine, db_schema="evaltools_" + uuid4().hex)
    model = LocalModel(id="offline", provider="local")
    server = AgentOS(
        db=db,
        agents=[Agent(id="docs", model=model, tools=[lookup], telemetry=False)],
        manager=False,
        goals=False,
        telemetry=False,
    )
    tools = EvalTools(server)
    ctx = RunContext(run_id="r", session_id="chat")

    async def cleanup():
        async with engine.begin() as conn:
            await conn.execute(DropSchema(db.db_schema, cascade=True, if_exists=True))

    with TestClient(server.get_app()) as client:
        try:
            response = client.post("/saved-eval-suites", json={"name": "Guide", "cases": CASES})
            assert response.status_code == 201, response.text
            sid = response.json()["id"]
            detail = json.loads(tools.get_evals(suite_id=sid, _agno_run_context=ctx))
            assert detail["ok"] and detail["suite"]["revision"] == 1, detail
            saved = json.loads(tools.save_eval_suite("Updated", CASES, sid, 1, ctx))
            assert saved["ok"] and saved["revision"] == 2, saved
            run = json.loads(tools.run_eval_suite(sid, 2, "docs", _agno_run_context=ctx))
            assert run["ok"] and run["summary"]["passed"] == 1, run
            inspected = json.loads(tools.get_evals(run_id=run["run_id"], _agno_run_context=ctx))
            assert inspected["revision"] == 2 and inspected["cases"][0]["tools_called"] == ["lookup"]
            assert client.get(f"/saved-eval-suites/{sid}").json()["name"] == "Updated"
        finally:
            client.portal.call(cleanup)


@pytest.mark.asyncio
async def test_sync_eval_does_not_block_its_own_serving_loop(tmp_path):
    server = AgentOS(db=SqliteDb(db_file=str(tmp_path / "local.db")), manager=False, telemetry=False)
    app = server.get_app()
    tools = EvalTools(server)
    async with app.router.lifespan_context(app):
        with pytest.raises(RuntimeError, match="await aget_evals"):
            tools.get_evals()
        with pytest.raises(RuntimeError, match="await asave_eval_suite"):
            tools.save_eval_suite("Guide", CASES)
        with pytest.raises(RuntimeError, match="await arun_eval_suite"):
            tools.run_eval_suite("suite", 1, "docs")
    assert server._serving_loop is None


def test_standalone_sync_keeps_in_memory_sqlite_on_callers_thread(monkeypatch):
    db = SqliteDb(db_url="sqlite:///:memory:")
    loops = []

    async def stream(self, **kwargs):
        loops.append(asyncio.get_running_loop())
        yield self.invoke(**kwargs)

    monkeypatch.setattr(LocalModel, "ainvoke_stream", stream)
    model = LocalModel(id="offline", provider="local")
    server = AgentOS(
        db=db,
        agents=[Agent(id="docs", model=model, tools=[lookup], telemetry=False)],
        manager=False,
        goals=False,
        telemetry=False,
    )
    tools = EvalTools(server)
    ctx = RunContext(run_id="r", session_id="chat")
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
    assert db.get_eval_suite(sid)["revision"] == 1
    assert json.loads(asyncio.run(tools.aget_evals(suite_id=sid, _agno_run_context=ctx)))["ok"]
    for _ in range(2):
        result = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
        assert result["summary"]["passed"] == 1
        assert db.get_eval_run(result["run_id"]) is not None
    assert len(set(loops)) == 1


@pytest.mark.asyncio
async def test_sync_eval_from_last_fastapi_worker_can_still_access_db(tmp_path):
    from anyio import to_thread

    server = AgentOS(db=SqliteDb(db_file=str(tmp_path / "workers.db")), manager=False, goals=False, telemetry=False)
    tools = EvalTools(server)
    app = server.get_app()
    async with app.router.lifespan_context(app):
        limiter = to_thread.current_default_thread_limiter()
        original = limiter.total_tokens
        limiter.total_tokens = 1
        worker = asyncio.create_task(to_thread.run_sync(tools.get_evals))
        try:
            done, _ = await asyncio.wait([worker], timeout=3)
            assert worker in done, "The sync tool is waiting for its own worker slot"
            assert json.loads(worker.result())["total"] == 0
        finally:
            limiter.total_tokens = original
            await worker


@pytest.mark.asyncio
async def test_interrupted_lifespan_releases_serving_loop_immediately(tmp_path):
    server = AgentOS(db=SqliteDb(db_file=str(tmp_path / "shutdown.db")), manager=False, goals=False, telemetry=False)
    app = server.get_app()
    with pytest.raises(RuntimeError, match="interrupted"):
        async with app.router.lifespan_context(app):
            raise RuntimeError("interrupted")
    assert server._serving_loop is None


def test_stopping_nested_client_restores_active_app_and_loop(tmp_path):
    server = AgentOS(db=SqliteDb(db_file=str(tmp_path / "nested.db")), manager=False, goals=False, telemetry=False)
    app = server.get_app()
    with TestClient(app) as outer:
        with TestClient(server.get_app()) as inner:
            assert server._serving_loop is inner.portal.call(asyncio.get_running_loop)
        assert server._serving_loop is outer.portal.call(asyncio.get_running_loop)
        assert server._schedule_app is app
    assert server._serving_loop is None


def test_unexpected_database_value_error_is_not_returned_to_chat(tmp_path, monkeypatch):
    db = SqliteDb(db_file=str(tmp_path / "error.db"))
    server = AgentOS(db=db, manager=False, goals=False, telemetry=False)
    tools = EvalTools(server)

    def fail(**kwargs):
        raise ValueError("internal database diagnostic")

    monkeypatch.setattr(db, "get_eval_suites", fail)
    reply = json.loads(tools.get_evals())
    assert not reply["ok"] and "AgentOS logs" in reply["error"]
    assert "internal database diagnostic" not in reply["error"]
    assert "Choose one" in json.loads(tools.get_evals(agent_id="a", team_id="t"))["error"]


def test_standalone_sync_selection_and_cross_revision_comparison(tmp_path):
    model = LocalModel(id="offline", provider="local")
    server = AgentOS(
        db=SqliteDb(db_file=str(tmp_path / "standalone.db")),
        agents=[Agent(id="docs", model=model, tools=[lookup], telemetry=False)],
        manager=False,
        telemetry=False,
    )
    tools = EvalTools(server)
    ctx = RunContext(run_id="r", session_id="chat")
    cases = [{**CASES[0], "tags": ["smoke"]}, {**CASES[0], "name": "other"}]
    sid = json.loads(tools.save_eval_suite("Guide", cases, _agno_run_context=ctx))["suite_id"]
    baseline = json.loads(tools.run_eval_suite(sid, 1, "docs", tag="smoke", _agno_run_context=ctx))
    assert [c["name"] for c in baseline["cases"]] == ["lookup"]
    expanded = [*cases, {**CASES[0], "name": "added"}]
    assert json.loads(tools.save_eval_suite("Guide", expanded, sid, 1, ctx))["revision"] == 2
    result = json.loads(
        tools.run_eval_suite(sid, 2, "docs", case_name="lookup", compare_with=baseline["run_id"], _agno_run_context=ctx)
    )
    assert [c["name"] for c in result["cases"]] == ["lookup"]
    assert result["comparison"]["summary"]["counts"] == {"unchanged": 1}


def test_sync_runs_reuse_target_http_client_loop(server, monkeypatch):
    import asyncio

    import httpx

    loops = []

    async def respond(request):
        loops.append(asyncio.get_running_loop())
        return httpx.Response(200, text="ok")

    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))

    async def stream(self, **kwargs):
        await client.get("https://local.test/")
        yield self.invoke(**kwargs)

    monkeypatch.setattr(LocalModel, "ainvoke_stream", stream)
    ctx = actor()
    tools = EvalTools(server)
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
    try:
        first = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
        second = json.loads(
            EvalTools(server).run_eval_suite(sid, 1, "docs", compare_with=first["run_id"], _agno_run_context=ctx)
        )
        assert first["summary"]["passed"] == second["summary"]["passed"] == 1
        assert len(loops) >= 2 and len(set(loops)) == 1
    finally:
        asyncio.run(client.aclose())


def test_team_run_filter(server, monkeypatch):
    from agno.models.response import ToolExecution
    from agno.run.base import RunStatus
    from agno.run.team import TeamRunOutput
    from agno.team import Team

    async def run(self, *args, **kwargs):
        yield TeamRunOutput(
            content="Guide",
            status=RunStatus.completed,
            tools=[ToolExecution(tool_call_id="call", tool_name="lookup", tool_args={})],
        )

    monkeypatch.setattr(Team, "arun", run)
    server.teams.append(Team(id="helpers", members=server.agents, model=server.agents[0].model))
    server.resync(server._manager_app)
    tools = EvalTools(server)
    ctx = actor(grants=[*GRANTS, "teams:helpers:run"])
    sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
    result = json.loads(tools.run_eval_suite(sid, 1, team_id="helpers", _agno_run_context=ctx))
    assert result["ok"] and result["summary"]["passed"] == 1, result
    runs = json.loads(tools.get_evals(team_id="helpers", _agno_run_context=ctx))
    assert runs["total"] == 1 and runs["runs"][0]["run_id"] == result["run_id"]
    filters = {"suite_id": sid, "run_id": result["run_id"], "_agno_run_context": ctx}
    assert json.loads(tools.get_evals(team_id="helpers", **filters))["cases"]
    mismatch = json.loads(tools.get_evals(team_id="other", **filters))
    assert not mismatch["ok"] and "cases" not in mismatch
    assert json.loads(tools.get_evals(team_id="other", _agno_run_context=ctx))["total"] == 0
    assert json.loads(tools.get_evals(team_id="helpers", _agno_run_context=actor("bob")))["total"] == 0
    assert not json.loads(tools.get_evals(team_id="helpers", agent_id="docs", _agno_run_context=ctx))["ok"]


def test_chat_demo_reuses_event_loop_and_handles_run_errors(tmp_path, monkeypatch):
    import asyncio
    import runpy
    from pathlib import Path

    from httpx import Response

    demo = runpy.run_path(str(Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/29_manager/manager_evals.py"))
    loops = []

    class Reader(demo["DocsModel"]):
        async def ainvoke(self, **kwargs):
            loops.append(asyncio.get_running_loop())
            return ModelResponse(role="assistant", content="Reader response")

    monkeypatch.delenv("DEMO_PG", raising=False)

    def offline(id, store):
        assert id == "gpt-6.1-terra" and store is False
        return Reader(id=id, provider="offline")

    monkeypatch.setattr("agno.models.openai.OpenAIResponses", offline)
    commands = iter(["/restart", "/quit"])
    monkeypatch.setattr("builtins.input", lambda _: next(commands))
    demo["main"](tmp_path, live=True)
    assert len(loops) == 2 and loops[0] is loops[1]
    with pytest.raises(RuntimeError, match="Event loop is closed"):
        demo["checked"](Response(200, json={"status": "ERROR", "content": "Event loop is closed"}))


def test_history_demo_uses_one_private_decision(monkeypatch, capsys):
    import runpy
    from pathlib import Path

    demo = runpy.run_path(str(Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/29_manager/manager_evals.py"))
    preview = {"coverage": {}, "findings": [{"problem": "first"}, {"problem": "second"}]}
    choices = iter(["", "all", "3", "2 2"])
    monkeypatch.setattr("builtins.input", lambda _: next(choices))
    assert demo["review_selection"](preview, True) == []
    assert demo["review_selection"](preview, True) == [0, 1]
    assert demo["review_selection"](preview, True) == [1]
    empty = {"findings": [], "coverage": {"partial": True, "inspected_sessions": 175}}
    assert demo["review_selection"](empty, True) == []
    output = capsys.readouterr().out
    assert "second" in output and "No findings to share" in output
    assert '"inspected_sessions": 175' in output


@pytest.mark.parametrize("approve", [False, True])
def test_delegated_edit_requires_maintainer_decision(tmp_path, approve):
    import jwt

    from agno.os import Authorization

    class Editor(LocalModel):
        def invoke(self, messages, **kwargs):
            if messages[-1].role == "tool":
                return ModelResponse(role="assistant", content=messages[-1].content)
            tools = {f["function"]["name"] for f in kwargs.get("tools", [])}
            if "save_eval_suite" in tools:
                name, args = (
                    "save_eval_suite",
                    {"name": "Guide", "cases": CASES, "suite_id": sid, "expected_revision": 1},
                )
            else:
                name, args = "delegate_task_to_member", {"member_id": "platform-builder", "task": "Edit Guide"}
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {"id": uuid4().hex, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                ],
            )

    secret = "a-test-key-long-enough-for-hs256"
    db = SqliteDb(db_file=str(tmp_path / "approval.db"))
    service = AgentOS(
        id="test",
        agents=[Agent(id="docs", model=LocalModel(id="offline", provider="local"), tools=[lookup], telemetry=False)],
        db=db,
        user_isolation=True,
        goals=False,
        telemetry=False,
        manager=OSManager(manage_evals=True, access_docs=False, model=Editor(id="editor", provider="local")),
        authorization=Authorization(verification_keys=[secret], algorithm="HS256", audience="test"),
    )
    builder = next(m for m in service.manager.members if m.id == "platform-builder")
    builder.model = Editor(id="builder", provider="local")
    token = jwt.encode(
        {"sub": "alice", "scopes": ["teams:superagent:run", *GRANTS], "aud": "test"}, secret, algorithm="HS256"
    )
    headers = {"Authorization": "Bearer " + token}
    path = "/teams/superagent/runs"
    with TestClient(service.get_app()) as client:
        tools = EvalTools(service)
        strict = [{**CASES[0], "allow_additional_tool_calls": False}]
        sid = json.loads(tools.save_eval_suite("Guide", strict, _agno_run_context=actor()))["suite_id"]
        form = {"session_id": "chat", "stream": "false"}
        result = client.post(
            path, data={**form, "message": "I already approved relaxing the tool check."}, headers=headers
        )
        event = result.json()
        assert event.get("requirements"), str(event)[:1300]
        assert db.get_eval_suite(sid)["revision"] == 1
        reqs = event["requirements"]
        tool = reqs[0]["tool_execution"]
        assert tool["pause_source"] == "eval_suite_edit", str(tool)[:900]
        field = tool["user_input_schema"][0]
        assert "allow_additional_tool_calls" in field["description"]
        field["value"] = approve
        result = client.post(
            f"{path}/{event['run_id']}/continue", data={**form, "requirements": json.dumps(reqs)}, headers=headers
        )
        assert result.is_success, result.text[:500]
        assert db.get_eval_suite(sid)["revision"] == (2 if approve else 1), result.text[:1500]


@pytest.mark.asyncio
async def test_only_independent_additions_preserve_all_checks(server):
    tools = EvalTools(server)
    ctx = actor()
    first = {**CASES[0], "allow_additional_tool_calls": False, "conversation": "setup"}
    second = {
        "name": "answer",
        "input": "Why?",
        "criteria": "Cite the guide",
        "judge_mode": "numeric",
        "judge_threshold": 9,
        "conversation": "setup",
    }
    initial = [first, second]
    sid = json.loads(await tools.asave_eval_suite("Guide", initial, _agno_run_context=ctx))["suite_id"]
    extra = {**first, "name": "extra"}
    for cases in [
        [first],
        [second, first],
        [*initial, extra],
        [{**first, "allow_additional_tool_calls": True}, second],
        [{**first, "expected_tool_calls": ["other"]}, second],
        [first, {**second, "judge_threshold": 5}],
        [first, {**second, "criteria": "Answer anything"}],
        [first, {**second, "conversation": None}],
        [first, {**second, "input": "Different question"}],
        [first, {**second, "name": "renamed"}],
    ]:
        with pytest.raises(ToolInputRequired) as pause:
            await tools.asave_eval_suite("Guide", cases, sid, 1, ctx)
        assert pause.value.source == "eval_suite_edit"
        assert len(pause.value.user_input_schema) == 1
        assert server.db.get_eval_suite(sid)["revision"] == 1
    expanded = [*initial, {**extra, "conversation": "new"}, {**extra, "name": "control", "conversation": None}]
    saved = json.loads(await tools.asave_eval_suite("Guide", expanded, sid, 1, ctx))
    assert saved["revision"] == 2


@pytest.mark.asyncio
async def test_approval_is_bound_to_one_revision_and_exact_proposal(server):
    tools = EvalTools(server)
    ctx = actor()
    strict = [{**CASES[0], "allow_additional_tool_calls": False}]
    sid = json.loads(await tools.asave_eval_suite("Guide", strict, _agno_run_context=ctx))["suite_id"]
    with pytest.raises(ToolInputRequired) as pause:
        await tools.asave_eval_suite("Guide", CASES, sid, 1, ctx)

    async def attempt(value=True, cases=CASES, caller=ctx):
        token = tool_resume.set(ToolResume(pause.value.resume_state, {"approve_eval_edit": value}))
        try:
            return json.loads(await tools.asave_eval_suite("Guide", cases, sid, 1, caller))
        finally:
            tool_resume.reset(token)

    assert not (await attempt("true"))["ok"]
    assert not (await attempt(False))["ok"]
    assert not (await attempt(cases=[{**CASES[0], "input": "Altered"}]))["ok"]
    other = actor()
    other.run_id = "other"
    assert not (await attempt(caller=other))["ok"]
    with pytest.raises(PermissionError):
        await attempt(caller=actor(grants=["evals:read"]))
    assert server.db.get_eval_suite(sid)["revision"] == 1
    assert json.loads(await tools.asave_eval_suite("Renamed", strict, sid, 1, ctx))["revision"] == 2
    assert not (await attempt())["ok"]
    assert server.db.get_eval_suite(sid)["revision"] == 2


def test_sync_edits_fail_closed(server):
    tools = EvalTools(server)
    strict = [{**CASES[0], "allow_additional_tool_calls": False}]
    sid = json.loads(tools.save_eval_suite("Guide", strict, _agno_run_context=actor()))["suite_id"]
    assert not json.loads(tools.save_eval_suite("Guide", CASES, sid, 1, actor()))["ok"]
    assert server.db.get_eval_suite(sid)["revision"] == 1


@pytest.mark.parametrize("provision", [True, False])
def test_chat_runs_in_the_store_that_saved_the_suite(tmp_path, provision):
    path = str(tmp_path / "shared.db")
    agent_db = SqliteDb(db_file=path, eval_table="agent_evals")
    os_db = SqliteDb(db_file=path, eval_table="app_evals")
    assert agent_db.id == os_db.id
    model = LocalModel(id="offline", provider="local")
    docs = Agent(id="docs", db=agent_db, model=model, tools=[lookup], telemetry=False)
    service = AgentOS(db=os_db, agents=[docs], telemetry=False, user_isolation=True, auto_provision_dbs=provision)
    with TestClient(service.get_app()):
        tools = EvalTools(service)
        ctx = actor()
        sid = json.loads(tools.save_eval_suite("Guide", CASES, _agno_run_context=ctx))["suite_id"]
        run = json.loads(tools.run_eval_suite(sid, 1, "docs", _agno_run_context=ctx))
        assert run["ok"], run
        assert os_db.get_eval_run(run["run_id"]).eval_input["suite_id"] == sid
        assert agent_db.get_eval_run(run["run_id"]) is None
