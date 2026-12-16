"""Exercise the external run lifecycle with the SDK fixtures, real OTel and SQLite."""

# Pytest injects the SDK fixtures imported from the adapter tests.
# ruff: noqa: F811

import asyncio

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from agno.agents import _tracing
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.run.agent import RunOutput
from agno.tracing import setup as tracing

from .test_claude import fake_sdk, scripted  # noqa: F401
from .test_codex import fake_sdk as codex_sdk  # noqa: F401

pytest.importorskip("openinference.instrumentation.agno")


@pytest.fixture(autouse=True)
def isolate_tracer(monkeypatch):
    monkeypatch.setattr(_tracing, "_tracer", None)
    monkeypatch.setattr(_tracing, "_provider", None)


@pytest.fixture
def traced(monkeypatch, tmp_path, request):
    db = getattr(request, "param", SqliteDb)(db_file=str(tmp_path / "traces.db"))
    spans = InMemorySpanExporter()
    monkeypatch.setattr(trace, "_TRACER_PROVIDER", None)
    monkeypatch.setattr(trace, "set_tracer_provider", lambda p: setattr(trace, "_TRACER_PROVIDER", p))
    monkeypatch.setattr(tracing, "_agno_tracer_provider", None)
    tracing.setup_tracing(db)
    provider = trace.get_tracer_provider()
    provider.add_span_processor(SimpleSpanProcessor(spans))
    try:
        yield db, spans
    finally:
        tracing.AgnoInstrumentor().uninstrument()
        provider.shutdown()


@pytest.mark.parametrize("agent_type", [ClaudeAgent, CodexAgent])
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("sync", [False, True])
async def test_one_span_per_turn(traced, fake_sdk, codex_sdk, agent_type, stream, sync):
    db, spans = traced
    agent = agent_type(id="builder", name="Builder")
    kwargs = dict(session_id="conversation", user_id="alice", stream=stream, yield_run_output=True)
    if sync:
        result = agent.run("hi", **kwargs)
        run = list(result)[-1] if stream else result
    else:
        result = agent.arun("hi", **kwargs)
        run = [item async for item in result][-1] if stream else await result
    assert isinstance(run, RunOutput) and run.content == "ok"
    (span,) = spans.get_finished_spans()
    assert span.parent is None
    assert span.attributes["input.value"] == "hi"
    assert span.attributes["output.value"] == "ok"
    stored = db.get_trace(run_id=run.run_id)
    assert stored.trace_id == format(span.context.trace_id, "032x")
    assert (stored.session_id, stored.agent_id, stored.user_id) == ("conversation", "builder", "alice")
    assert stored.total_spans == 1


@pytest.mark.parametrize("stream", [True, False])
async def test_codex_tool_notifications(traced, codex_sdk, stream):
    from .test_codex import (
        _agent_message,
        _completed,
        _item,
        _single_request,
        _started,
        _token_usage_updated,
        _turn_completed,
    )

    db, spans = traced
    command = _item(
        type="commandExecution",
        id="cmd",
        command="/bin/zsh -lc 'git diff --password=PRIVATE'",
        exit_code=1,
        aggregated_output="PRIVATE" * 10000,
    )
    patch = _item(type="fileChange", id="edit", changes=[_item(path="src.py", kind="add", diff="PRIVATE").root])
    mcp = _item(type="mcpToolCall", id="docs", server="docs", tool="lookup", arguments={"token": "PRIVATE"})
    search = _item(type="webSearch", id="web", query="agno")
    spawn = _item(type="collabAgentToolCall", id="child", tool="spawnAgent", status="completed")
    codex_sdk.notifications = [
        _started(command),
        _started(command),
        _started(patch),
        _completed(patch),
        _completed(command),
        _completed(command),
        _completed(mcp),
        _completed(search),
        _completed(spawn),
        _token_usage_updated(_single_request()),
        _agent_message("m", "ok"),
        _turn_completed(),
    ]
    agent = CodexAgent(id="coder", model="test-model")
    if stream:
        async for _ in agent.arun("test", stream=True):
            pass
    else:
        await agent.arun("test")
    *children, root = spans.get_finished_spans()
    assert len(children) == 5
    assert {s.name for s in children} == {"shell", "apply_patch", "mcp__docs__lookup", "web_search", "spawnAgent"}
    for child in children:
        assert child.parent.span_id == root.context.span_id
        assert child.context.trace_id == root.context.trace_id
        assert child.start_time <= child.end_time
        assert "PRIVATE" not in repr(child.attributes)
    by_name = {s.name: s for s in children}
    assert by_name["shell"].status.status_code == trace.StatusCode.ERROR
    assert "git diff" in by_name["shell"].attributes["input.value"]
    assert "src.py" in by_name["apply_patch"].attributes["input.value"]
    assert root.status.status_code == trace.StatusCode.OK
    assert root.attributes["llm.model_name"] == "test-model"
    assert root.attributes["llm.token_count.prompt_details.cache_read"] == 11008
    assert db.get_trace(run_id=root.attributes["agno.run.id"]).total_spans == 6


async def test_native_codex_operations_do_not_copy_payloads(traced, codex_sdk):
    import json
    from types import SimpleNamespace

    from .test_codex import _agent_message, _completed, _item, _turn_completed

    read = _item(type="read", command="PRIVATE", path=SimpleNamespace(root="notes.py"))
    codex_sdk.notifications = [
        _completed(
            _item(type="commandExecution", id="c", command="/bin/zsh -lc 'cat notes.py'", command_actions=[read])
        ),
        _completed(_item(type="imageView", id="v", path="plot.png")),
        _completed(_item(type="imageGeneration", id="g", failure="PRIVATE", result="PRIVATE")),
        _completed(_item(type="subAgentActivity", id="a", kind="interrupted", agent_path="PRIVATE")),
        _agent_message("m", "ok"),
        _turn_completed(),
    ]
    await CodexAgent().arun("inspect")
    shell, view, generate, activity, root = traced[1].get_finished_spans()
    assert json.loads(shell.attributes["input.value"]) == {
        "command": "cat",
        "actions": [{"kind": "read", "path": "notes.py"}],
    }
    assert json.loads(view.attributes["input.value"]) == {"path": "plot.png"}
    assert generate.status.status_code == activity.status.status_code == trace.StatusCode.ERROR
    assert activity.attributes["output.value"] == "interrupted"
    for span in (shell, view, generate, activity):
        assert span.parent.span_id == root.context.span_id
        assert span.attributes["agno.tool.timing"] == "observed"
        assert "PRIVATE" not in span.to_json()


@pytest.mark.parametrize("stream", [True, False])
async def test_claude_subagent(traced, scripted, stream):
    from .test_claude import _tool_turn

    db, spans = traced
    turns, _, _ = scripted
    parent = _tool_turn("go")
    parent[2].content[0].id = "parent"
    parent[2].content[0].name = "Agent"
    parent[3].content[0].tool_use_id = "parent"
    child = _tool_turn("child")
    for message in child[2:4]:
        message.parent_tool_use_id = "parent"
    turns.append([*parent[:3], child[2], child[3], *parent[3:]])
    agent = ClaudeAgent(db=db)
    if stream:
        async for _ in agent.arun("go", stream=True):
            pass
    else:
        await agent.arun("go")
    bash, subagent, root = spans.get_finished_spans()
    assert (bash.name, subagent.name) == ("Bash", "Agent")
    assert bash.parent.span_id == subagent.context.span_id
    assert subagent.parent.span_id == root.context.span_id


async def test_claude_fork_does_not_retrace_old_tools(traced, scripted):
    from .test_claude import _tool_turn

    db, spans = traced
    turns, _, _ = scripted
    turns.extend([_tool_turn("go"), _tool_turn("next", "fork-1")])
    agent = ClaudeAgent(db=db)
    source = await agent.arun("go", session_id="s")
    branch = await agent.acontinue_run(run_id=source.run_id, session_id="s", continue_from=3, fork=True, input="next")
    assert branch.run_id != source.run_id
    assert len(spans.get_finished_spans()) == 4
    assert spans.get_finished_spans()[-1].attributes["agno.run.source_id"] == source.run_id


@pytest.mark.parametrize("status", ["failed", "interrupted"])
@pytest.mark.parametrize("stream", [True, False])
async def test_interrupted_tool(traced, codex_sdk, status, stream):
    from .test_codex import _item, _started, _turn_completed

    _, spans = traced
    codex_sdk.notifications = [
        _started(_item(type="commandExecution", id="abc", command="ls")),
        _turn_completed(status, "sk-testcredential"),
    ]
    agent = CodexAgent(retries=0)
    if stream:
        async for _ in agent.arun("go", stream=True):
            pass
    else:
        await agent.arun("go")
    child, root = spans.get_finished_spans()
    assert child.status.status_code == root.status.status_code == trace.StatusCode.ERROR
    assert root.attributes["agno.run.status"] == ("CANCELLED" if status == "interrupted" else "ERROR")
    assert "sk-testcredential" not in root.to_json()
    assert_clean()


def assert_clean():
    processor = trace.get_tracer_provider()._active_span_processor._span_processors[0]
    assert not processor._positions and not processor._open_spans and not processor._run_trace_ids


@pytest.mark.parametrize("confirmed", [True, False])
async def test_approval_keeps_original_span(traced, confirmed):
    from .test_native_hitl import Harness, answered, pending, submit_decisions

    db, spans = traced
    agent = Harness(id="test", db=db, hitl_timeout=30)
    task = asyncio.create_task(agent.arun("go", session_id="session", run_id="run"))
    try:
        run = await pending(agent)
        await submit_decisions(agent, "run", "session", None, answered(run, confirmed))
        result = await asyncio.wait_for(task, 30)
        tool, root = spans.get_finished_spans()
        assert tool.attributes["output.value"] == ("approved" if confirmed else "denied")
        assert tool.parent.span_id == root.context.span_id
        assert result.run_id == root.attributes["agno.run.id"] == "run"
        assert_clean()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_interleaved_streams_under_foreign_root(traced, codex_sdk):
    db, _ = traced
    agent = CodexAgent()
    with trace.get_tracer("fastapi").start_as_current_span("request") as request:
        a = agent.arun("a", stream=True, session_id="a", run_id="a")
        b = agent.arun("b", stream=True, session_id="b", run_id="b")
        await a.__anext__()
        await b.__anext__()
        assert trace.get_current_span() is request
        await a.aclose()
        async for _ in b:
            assert trace.get_current_span() is request
    first, second = db.get_trace(run_id="a"), db.get_trace(run_id="b")
    assert first.trace_id != second.trace_id
    assert first.status == "ERROR" and second.status == "OK"
    assert_clean()


async def test_task_cancelled_mid_tool(traced, monkeypatch):
    from agno.models.response import ToolExecution
    from agno.run.agent import ToolCallStartedEvent

    ready = asyncio.Event()

    async def blocked(*args, **kwargs):
        yield ToolCallStartedEvent(tool=ToolExecution(tool_name="Read", tool_call_id="t"))
        ready.set()
        await asyncio.Event().wait()

    agent = ClaudeAgent()
    monkeypatch.setattr(agent, "_arun_adapter_stream", blocked)

    async def run():
        async for _ in agent.arun("go", stream=True):
            pass

    task = asyncio.create_task(run())
    await asyncio.wait_for(ready.wait(), 10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    tool, root = traced[1].get_finished_spans()
    assert tool.status.status_code == trace.StatusCode.ERROR
    assert root.attributes["agno.run.status"] == "CANCELLED"
    assert_clean()


async def test_background_and_queue(traced, codex_sdk):
    from agno.run.background import await_background_runs

    from ._queue_harness import run_through_queue

    db, spans = traced
    agent = CodexAgent(id="coder", db=db)
    run = await agent.arun("go", background=True, session_id="bg")
    await await_background_runs()
    job = await run_through_queue(agent, stream=True)
    assert job["status"] == "completed"
    assert {s.attributes["agno.run.id"] for s in spans.get_finished_spans()} == {run.run_id, job["id"]}
    assert db.get_trace(run_id=run.run_id).session_id == "bg"
    assert db.get_trace(run_id=job["id"]).session_id == "s"


@pytest.mark.parametrize("kind", ["workflow", "team"])
@pytest.mark.parametrize("stream", [True, False])
async def test_real_delegation(traced, fake_sdk, kind, stream):
    from agno.workflow import Step, Workflow
    from tests.unit.team.test_external_agent_members import _delegate, _member, _team

    db, _ = traced
    coder = _member(db)
    if kind == "workflow":
        parent = Workflow(id="wf", name="Flow", steps=[Step(name="write", agent=coder)], db=db)
    else:
        parent = _team(db, [coder], [_delegate(coder.id, "write", "t1"), ("content", "done")])
    if stream:
        async for _ in parent.arun("go", session_id="top", stream=True, stream_events=True):
            pass
    else:
        await parent.arun("go", session_id="top")
    (stored,), count = db.get_traces()
    spans = db.get_spans(trace_id=stored.trace_id)
    (external,) = [s for s in spans if s.attributes.get("agno.agent.sdk")]
    assert count == 1 and stored.session_id == "top"
    assert external.parent_span_id in {s.span_id for s in spans}
    assert external.attributes["agno.parent.run.id"] == stored.run_id
    assert external.attributes["agno.run.id"] != stored.run_id
    assert_clean()


def test_rest_and_trace_tree(traced, codex_sdk):
    from fastapi.testclient import TestClient

    from agno.os import AgentOS

    from .test_codex import _agent_message, _single_request, _token_usage_updated, _turn_completed

    db, _ = traced
    codex_sdk.notifications = [_token_usage_updated(_single_request()), _agent_message("m", "ok"), _turn_completed()]
    app = AgentOS(agents=[CodexAgent(id="coder", db=db, approval_mode="deny_all")], db=db, tracing=True).get_app()
    with TestClient(app) as client:
        response = client.post("/agents/coder/runs", data={"message": "go", "stream": "false"})
        assert response.status_code == 200
        stored = db.get_trace(run_id=response.json()["run_id"])
        tree = client.get(f"/traces/{stored.trace_id}").json()["tree"]
        assert len(tree) == 1 and tree[0]["type"] == "AGENT"
        assert tree[0]["metadata"]["total_input_tokens"] == 14675
        assert db.get_traces()[1] == 1


async def test_mcp(traced, fake_sdk):
    from fastmcp import Client

    from agno.os import AgentOS
    from agno.os.mcp import build_mcp_server

    db, _ = traced
    os = AgentOS(agents=[ClaudeAgent(id="coder", db=db)], db=db, tracing=True, mcp=True)
    async with Client(build_mcp_server(os)) as client:
        result = await client.call_tool("run_agent", {"agent_id": "coder", "message": "go"})
    stored = db.get_trace(run_id=result.data["run_id"])
    assert stored.agent_id == "coder" and stored.total_spans == 1


@pytest.mark.parametrize("traced", [AsyncSqliteDb], indirect=True)
@pytest.mark.parametrize("sync", [True, False])
async def test_async_db_export_finishes_before_loop_closes(traced, scripted, sync):
    from .test_claude import _tool_turn

    db, _ = traced
    scripted[0].append(_tool_turn("go"))
    agent = ClaudeAgent()
    result = agent.run("go") if sync else await agent.arun("go")
    stored = await db.get_trace(run_id=result.run_id)
    assert stored.total_spans == 2
    assert len(await db.get_spans(trace_id=stored.trace_id)) == 2


def test_application_provider_and_disabled(monkeypatch, tmp_path, codex_sdk):
    provider = TracerProvider()
    spans = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(spans))
    monkeypatch.setattr(trace, "_TRACER_PROVIDER", provider)
    agent = CodexAgent()
    try:
        agent.run("off")
        assert not spans.get_finished_spans()
        tracing.setup_tracing(SqliteDb(db_file=str(tmp_path / "unused.db")))
        assert trace.get_tracer_provider() is provider
        agent.run("on")
        assert len(spans.get_finished_spans()) == 1
    finally:
        provider.shutdown()


def test_masked_and_suppressed(traced, scripted):
    from openinference.instrumentation import suppress_tracing, using_trace_config

    from .test_claude import _tool_turn

    scripted[0].extend([_tool_turn("private"), _tool_turn("private")])
    agent = ClaudeAgent()
    with suppress_tracing():
        agent.run("private")
    with using_trace_config(hide_inputs=True, hide_outputs=True):
        agent.run("private")
    tool, root = traced[1].get_finished_spans()
    for span in (tool, root):
        assert span.attributes["input.value"] == "__REDACTED__"
        assert span.attributes["output.value"] == "__REDACTED__"


async def test_export_failure_does_not_change_result(traced, codex_sdk, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(traced[0], "upsert_trace", fail)
    assert (await CodexAgent().arun("go")).content == "ok"
    assert_clean()


@pytest.mark.parametrize("stream", [True, False])
async def test_sandbox_host_traces_once(traced, stream, monkeypatch):
    from agno.sandbox import _harness
    from agno.sandbox.fixture import FixtureAgent
    from tests.unit.sandbox.test_sandbox_param import FakeCoordinator, FakeSandbox

    coordinator = FakeCoordinator()
    monkeypatch.setattr(_harness, "coordinator", lambda agent: coordinator)
    agent = FixtureAgent(id="sandbox", sandbox=FakeSandbox(env={"AGNO_SANDBOX_TEST_RUNTIME": "1"}))
    if stream:
        assert [e.content async for e in agent.arun("go", stream=True)] == ["one", "two"]
    else:
        assert (await agent.arun("go")).content == "done"
    (span,) = traced[1].get_finished_spans()
    assert span.attributes["output.value"] == "done"
    assert span.attributes["agno.run.id"] == coordinator.calls[0][1]["run_id"]


async def test_other_external_adapters(traced, monkeypatch):
    from agno.agents.antigravity import AntigravityAgent
    from agno.agents.dspy import DSPyAgent
    from agno.agents.langgraph import LangGraphAgent
    from agno.agents.unavailable import UnavailableExternalAgent

    async def echo(input, **kwargs):
        await asyncio.sleep(0)
        return input

    agents = [AntigravityAgent(id="gravity"), DSPyAgent(id="dspy"), LangGraphAgent(id="graph")]
    for agent in agents:
        monkeypatch.setattr(agent, "_arun_adapter", echo)
    agents.append(UnavailableExternalAgent(id="gone"))
    results = await asyncio.gather(*(agent.arun(agent.id, session_id=agent.id) for agent in agents))
    assert len({s.context.trace_id for s in traced[1].get_finished_spans()}) == 4
    for result in results:
        stored = traced[0].get_trace(run_id=result.run_id)
        assert stored.session_id == stored.agent_id == result.agent_id
        assert stored.status == ("ERROR" if result.agent_id == "gone" else "OK")
    assert_clean()


async def test_super_agent_runner(traced, codex_sdk):
    from agno.os import AgentOS
    from agno.os.manager.background_runs import BackgroundRunTools
    from agno.run import RunContext
    from agno.tracing.processor import AGNO_INSTRUMENTATION_SCOPE

    db, spans = traced
    agent = CodexAgent(id="coder", db=db, approval_mode="deny_all")
    tools = BackgroundRunTools(agent_os=AgentOS(agents=[agent], db=db), include_agents=[agent])
    context = RunContext(run_id="manager", session_id="chat", user_id="alice")
    with trace.get_tracer(AGNO_INSTRUMENTATION_SCOPE).start_as_current_span("Super Agent.arun") as parent:
        result = await tools.arun_agent("coder", "go", _agno_run_context=context)
        assert "COMPLETED" in result
    child, _ = spans.get_finished_spans()
    assert child.parent.span_id == parent.get_span_context().span_id
    assert child.attributes["agno.parent.run.id"] == "manager"
    assert child.attributes["user.id"] == "alice"


async def test_automatic_approval(traced, codex_sdk):
    from types import SimpleNamespace

    from .test_codex import _completed, _item, _started, _turn_completed

    call = _item(type="commandExecution", id="cmd", command="pwd", exit_code=0)
    approval = SimpleNamespace(
        method="item/autoApprovalReview/completed",
        payload=SimpleNamespace(
            review=SimpleNamespace(status="approved", rationale="PRIVATE"),
            review_id="review",
            target_item_id="cmd",
            started_at_ms=1100,
            completed_at_ms=1200,
        ),
    )
    call.root.started_at_ms = 1000
    call.root.completed_at_ms = 1300
    codex_sdk.notifications = [_started(call), approval, _completed(call), _turn_completed()]
    await CodexAgent().arun("go")
    review, shell, root = traced[1].get_finished_spans()
    assert review.parent.span_id == shell.context.span_id
    assert shell.parent.span_id == root.context.span_id
    assert review.end_time - review.start_time == 100_000_000
    assert review.attributes["output.value"] == "approved"
    assert "PRIVATE" not in review.to_json()


@pytest.mark.parametrize("stream", [False, True])
def test_parallel_workflow_with_sdk_sibling(traced, fake_sdk, codex_sdk, stream):
    from agno.agent import Agent
    from agno.workflow import Parallel, Workflow
    from tests.unit.tracing.test_setup import MockModel

    db, _ = traced
    workflow = Workflow(
        id="parallel",
        name="Parallel",
        steps=[
            Parallel(
                ClaudeAgent(id="claude", name="Claude"),
                CodexAgent(id="codex", name="Codex"),
                Agent(model=MockModel(), name="Native", id="native", telemetry=False),
                name="review",
            )
        ],
    )
    output = workflow.run("review", stream=stream, stream_events=True)
    if stream:
        list(output)
    (stored,), count = db.get_traces()
    assert count == 1
    spans = db.get_spans(trace_id=stored.trace_id)
    agents = [span for span in spans if span.attributes.get("openinference.span.kind") == "AGENT"]
    assert {s.attributes["agno.agent.id"] for s in agents} == {"claude", "codex", "native"}
    assert len({s.parent_span_id for s in agents}) == 3
    assert_clean()


def test_without_optional_dependencies():
    import subprocess
    import sys

    # Run in a fresh interpreter so already-loaded modules cannot hide an eager import.
    script = """
import sys
sys.modules['opentelemetry'] = None
sys.modules['openinference'] = None
from agno.agents.base import BaseExternalAgent
class Echo(BaseExternalAgent):
    async def _arun_adapter(self, input, **kwargs):
        return input
assert Echo().run('ok').content == 'ok'
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=30)


def test_batched_follow_up_preserves_trace_identity(monkeypatch, tmp_path, codex_sdk):
    from .test_codex import _agent_message, _completed, _item, _turn_completed

    db = SqliteDb(db_file=str(tmp_path / "batched.db"))
    monkeypatch.setattr(trace, "_TRACER_PROVIDER", None)
    monkeypatch.setattr(trace, "set_tracer_provider", lambda p: setattr(trace, "_TRACER_PROVIDER", p))
    monkeypatch.setattr(tracing, "_agno_tracer_provider", None)
    tracing.setup_tracing(db, batch_processing=True, max_export_batch_size=1)
    provider = trace.get_tracer_provider()
    try:
        codex_sdk.notifications = [
            _completed(_item(type="commandExecution", id="call", command="ls", exit_code=0)),
            _agent_message("m", "ok"),
            _turn_completed(),
        ]
        agent = CodexAgent(id="coder", db=db, approval_mode="deny_all")
        first = agent.run("inspect", session_id="s")
        second = agent.run("again", session_id="s")
        assert provider.force_flush()
        traces, count = db.get_traces(session_id="s")
        assert count == 2
        assert {t.run_id for t in traces} == {first.run_id, second.run_id}
        for held in traces:
            spans = db.get_spans(trace_id=held.trace_id)
            root, tool = sorted(spans, key=lambda s: bool(s.parent_span_id))
            assert tool.parent_span_id == root.span_id
            assert root.attributes["agno.run.id"] == tool.attributes["agno.run.id"] == held.run_id
        assert_clean()
    finally:
        tracing.AgnoInstrumentor().uninstrument()
        provider.shutdown()
