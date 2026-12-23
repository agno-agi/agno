"""Direct calls use the registered Function and never borrow a previous run."""

import asyncio
from threading import get_ident
from typing import Optional, Sequence
from unittest.mock import Mock

import pytest
from pydantic import BaseModel

from agno.approval.decorator import approval
from agno.exceptions import AgnoError, RunCancelledException
from agno.media import Image
from agno.run import RunContext
from agno.run.authorization import RunAuthorization, authorization_scope, current_authorization, requires_permission
from agno.tools import Function, FunctionCall, Toolkit, ToolResult, tool


class Answer(BaseModel):
    text: str


async def test_returns_and_errors():
    @tool
    def greet(name: str, times: int = 1, suffix: Optional[str] = None) -> str:
        return name * times + (suffix or "")

    assert not callable(greet)
    assert greet.invoke(name="hi") == "hi"
    assert await greet.ainvoke(name="hi", times="2", suffix="!") == "hihi!"
    with pytest.raises(AgnoError, match="times"):
        greet.invoke(name="hi", times="bad")

    for value in (
        None,
        "",
        {},
        Answer(text="ok"),
        ToolResult(
            content="ok",
            structured_content={"a": 1},
            metadata={"key": "value"},
            images=[Image(url="https://example.org/a.png")],
        ),
        ToolResult(content="offline", is_error=True),
    ):

        def answer():
            return value

        assert Function.from_callable(answer).invoke() is value

    @tool(output_schema=Answer)
    def invalid() -> ToolResult:
        return ToolResult(content="private", structured_content={"missing": 0})

    rejected = invalid.invoke()
    assert rejected.is_error and "private" not in rejected.content

    @tool
    def fail():
        raise RuntimeError("offline")

    with pytest.raises(AgnoError, match="offline"):
        await fail.ainvoke()
    assert FunctionCall(function=fail).execute().status == "failure"
    with pytest.raises(AgnoError, match="Entrypoint"):
        Function(name="missing").invoke()


async def test_logical_names_selection_filters_and_fallback():
    def lookup(name: str, tool_name: str, arguments: int):
        return name, tool_name, arguments

    async def alookup(**kwargs):
        return "async"

    def worker():
        return get_ident()

    args = dict(name="A", tool_name="B", arguments="3")
    kit = Toolkit(tools=[lookup], async_tools=[(alookup, "lookup")])
    assert not callable(kit)
    assert kit.invoke(**args) == ("A", "B", 3)
    assert await kit.ainvoke(**args) == "async"
    kit.register(worker)
    with pytest.raises(ValueError, match="lookup, worker"):
        kit.invoke()
    with pytest.raises(ValueError, match="missing"):
        await kit.ainvoke("missing")
    assert kit.invoke("lookup", **args) == ("A", "B", 3)
    assert await kit.ainvoke("lookup", **args) == "async"
    assert await kit.ainvoke("worker") != get_ident()
    for filters in (dict(include_tools=["worker"]), dict(exclude_tools=["lookup"])):
        filtered = Toolkit(tools=[lookup, worker], **filters)
        assert filtered.invoke() == get_ident()
        with pytest.raises(ValueError, match="lookup"):
            await filtered.ainvoke("lookup")
    only_async = Toolkit(tools=[alookup])
    assert await only_async.ainvoke() == "async"
    with pytest.raises(AgnoError, match="ainvoke"):
        only_async.invoke()
    only_async.register(worker)
    with pytest.raises(ValueError, match="Select"):
        only_async.invoke()
    with pytest.raises(ValueError, match="no available"):
        Toolkit().invoke()


async def test_hooks_replay_on_cache_hit_and_mixed_hooks_run_off_loop(tmp_path):
    events = []

    def before(fc):
        events.append(("before", fc.arguments))

    def around(function, args):
        events.append("around")
        return function(**args)

    def after(fc):
        events.append(("after", fc.result))

    @tool(pre_hook=before, post_hook=after, tool_hooks=[around], cache_results=True, cache_dir=str(tmp_path))
    def echo(text: str):
        events.append("echo")
        return text

    assert echo.invoke(text="x") == await echo.ainvoke(text="x") == "x"
    assert events == [
        ("before", {"text": "x"}),
        "around",
        "echo",
        ("after", "x"),
        ("before", {"text": "x"}),
        "around",
        ("after", "x"),
    ]

    async def gate():
        events.append("gate")

    async def middleware(function):
        events.append("middleware")
        return await function()

    @tool(pre_hook=gate, tool_hooks=[middleware], post_hook=after)
    def worker():
        return get_ident()

    with pytest.raises(AgnoError, match="ainvoke"):
        worker.invoke()
    thread = await worker.ainvoke()
    assert thread != get_ident()
    assert events[-3:] == ["gate", "middleware", ("after", thread)]


async def test_concurrent_calls_cannot_supply_or_reuse_identity():
    stale = RunContext(run_id="previous", session_id="previous", authorization=Mock(spec=RunAuthorization))

    @tool
    async def inspect_call(text: str, agent, team, run_context, fc, ctx: Optional[RunContext] = None, images=None):
        await asyncio.sleep(0)
        assert agent is team is run_context is ctx is images is current_authorization() is None
        assert fc.arguments == {"text": text}
        return fc

    inspect_call._agent = inspect_call._team = object()
    inspect_call._run_context = stale
    inspect_call._images = [Image(url="https://example.org/previous")]
    for name in ("agent", "team", "run_context", "ctx", "_agno_run_context", "fc"):
        with pytest.raises(AgnoError, match=f"cannot accept {name}:"):
            await inspect_call.ainvoke(text="one", **{name: stale})
    a, b = await asyncio.gather(inspect_call.ainvoke(text="one"), inspect_call.ainvoke(text="two"))
    assert a is not b and a.function is not b.function
    assert inspect_call._run_context is stale
    assert a.arguments == {"text": "one"} and b.arguments == {"text": "two"}


def test_forwarded_arguments_cannot_supply_runtime_identity():
    @tool
    def forward(**kwargs):
        return kwargs

    for name in ("agent", "team", "run_context", "_agno_agent", "fc"):
        with pytest.raises(AgnoError, match=f"cannot accept {name}:"):
            forward.invoke(name="ok", **{name: "forged"})
    assert forward.invoke(name="ok", images=["a"]) == {"name": "ok", "images": ["a"]}


async def test_callers_can_pass_media(tmp_path):
    first, second = Image(url="https://example.org/a.png"), Image(url="https://example.org/b.png")
    seen = []

    async def around(function, args):
        return await function(**args)

    def describe(prompt: str, images: Optional[Sequence[Image]] = None):
        seen.append(images)
        return [image.url for image in images or ()]

    plain = Function(name="describe", entrypoint=describe, cache_results=True, cache_dir=str(tmp_path))
    hooked = Function(name="describe", entrypoint=describe, tool_hooks=[around])
    assert plain.invoke(prompt="x", images=[first]) == [first.url]
    # Media is not part of the cache key, so another image must not reuse the entry.
    assert await plain.ainvoke(prompt="x", images=[second]) == [second.url]
    assert await hooked.ainvoke(prompt="x", images=[first]) == [first.url]
    assert plain.invoke(prompt="x") == []
    assert seen == [[first], [second], [first], None]


async def test_current_permission_gate_and_cache_isolation(tmp_path):
    @tool(cache_results=True, cache_dir=str(tmp_path))
    @requires_permission("docs", "read")
    def read(agent=None):
        return "previous" if agent else "standalone"

    read._agent = object()
    assert FunctionCall(function=read).execute().result == "previous"
    assert read.invoke() == "standalone"
    authority = Mock(spec=RunAuthorization, enforce_tools=True)
    authority.require.side_effect = PermissionError("denied")
    with authorization_scope(lambda: authority):
        with pytest.raises(AgnoError, match="denied"):
            await read.ainvoke()
    authority.require.assert_called_once_with("docs", "read")


@pytest.mark.parametrize(
    "flag", ["requires_confirmation", "requires_user_input", "external_execution", "approval_type"]
)
async def test_pause_requires_runtime(flag):
    fn = Function(
        name="guarded",
        entrypoint=lambda: pytest.fail("executed"),
        **{flag: "audit" if flag == "approval_type" else True},
    )
    with pytest.raises(AgnoError, match="Agent or Team"):
        fn.invoke()
    with pytest.raises(AgnoError, match="Agent or Team"):
        await fn.ainvoke()


async def test_connections_and_approval_sentinel():
    @approval
    def change():
        pytest.fail("executed")

    kit = Toolkit(tools=[change])
    with pytest.raises(AgnoError, match="approval"):
        kit.invoke()
    kit._requires_connect = True
    with pytest.raises(AgnoError, match="connection"):
        await kit.ainvoke()


async def test_lazy_results_and_cancellation():
    @tool
    def items():
        yield "first"

    @tool
    async def stream():
        yield "second"

    assert list(items.invoke()) == ["first"]
    with pytest.raises(AgnoError, match="ainvoke"):
        stream.invoke()
    assert [item async for item in await stream.ainvoke()] == ["second"]

    @tool
    def cancelled():
        raise RunCancelledException("cancelled")

    with pytest.raises(RunCancelledException):
        cancelled.invoke()
    started = asyncio.Event()

    @tool
    async def wait():
        started.set()
        await asyncio.sleep(60)

    task = asyncio.create_task(wait.ainvoke())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize("async_mode", [False, True])
async def test_knowledge_closures_cannot_reuse_a_run(async_mode):
    from unittest.mock import AsyncMock

    from agno.agent import Agent
    from agno.knowledge import Knowledge
    from agno.knowledge.document import Document
    from agno.run.agent import RunOutput
    from agno.session import AgentSession
    from agno.team import Team
    from agno.team import _default_tools as team_tools

    context = RunContext(run_id="old", session_id="s", user_id="previous")
    output = RunOutput()
    knowledge = Knowledge()
    knowledge.search = Mock(return_value=[Document(content="sample")])
    knowledge.asearch = AsyncMock(return_value=[Document(content="sample")])
    agent = Agent(knowledge=knowledge, update_knowledge=True, telemetry=False)
    team = Team(members=[agent], knowledge=knowledge, telemetry=False)
    args = (output, context, AgentSession(session_id="s"))
    generated = await agent.aget_tools(*args) if async_mode else agent.get_tools(*args)
    assert {t.name for t in generated} >= {"search_knowledge_base", "add_to_knowledge"}
    generated.extend(
        [
            team_tools.create_knowledge_search_tool(team, run_context=context, async_mode=async_mode),
            team_tools.create_add_to_knowledge_tool(team, run_context=context),
            *knowledge.get_tools(run_context=context, async_mode=async_mode),
            *knowledge.get_tools(run_response=output, async_mode=async_mode, enable_agentic_filters=True),
        ]
    )
    for fn in generated:
        inputs = {"query": "new"}
        if fn.name == "add_to_knowledge":
            inputs["result"] = "answer"
        with pytest.raises(AgnoError, match="bound to a run"):
            if async_mode:
                await fn.ainvoke(**inputs)
            else:
                fn.invoke(**inputs)
    assert output.references is None
    knowledge.search.assert_not_called()
    knowledge.asearch.assert_not_called()

    # A managed call still has its original identity and reference output.
    (bound,) = knowledge.get_tools(run_context=context, run_response=output)
    call = FunctionCall(function=bound, arguments={"query": "old"})
    assert call.execute().status == "success"
    assert knowledge.search.call_args.kwargs["user_id"] == "previous"
    assert [r.query for r in output.references] == ["old"]
    (unbound,) = knowledge.get_tools()
    assert "sample" in unbound.invoke(query="new")
    assert knowledge.search.call_args.kwargs["user_id"] is None


async def test_async_callable_objects_are_awaited_before_execution():
    from agno.exceptions import StopAgentRun

    events = []

    class Gate:
        async def __call__(self, fc):
            events.append(fc.function.name)
            raise StopAgentRun("disabled")

    class Lookup:
        async def __call__(self, query: str):
            events.append(query)
            return query

    class Around:
        async def __call__(self, function, args):
            events.append("around")
            return await function(**args)

    class After:
        async def __call__(self, fc):
            events.append(("after", fc.result))

    gate = Gate()

    @tool(pre_hook=gate)
    def protected():
        pytest.fail("the pre-hook must run first")

    with pytest.raises(AgnoError, match="ainvoke"):
        protected.invoke()
    with pytest.raises(StopAgentRun, match="disabled"):
        await protected.ainvoke()
    assert protected.pre_hook is gate
    lookup = Function(name="lookup", entrypoint=Lookup(), tool_hooks=[Around()], post_hook=After())
    with pytest.raises(AgnoError, match="ainvoke"):
        lookup.invoke(query="query")
    assert await lookup.ainvoke(query="query") == "query"
    assert events == ["protected", "around", "query", ("after", "query")]


async def test_direct_pre_hook_errors_stop_the_call_without_changing_managed_execution():
    calls = []

    def check(run_context: RunContext):
        if run_context.user_id != "owner":
            raise PermissionError("denied")

    async def denied():
        raise PermissionError("denied")

    @tool(pre_hook=check)
    def guarded():
        calls.append("executed")

    with pytest.raises(AgnoError, match="pre-hook"):
        guarded.invoke()
    with pytest.raises(AgnoError, match="pre-hook"):
        await guarded.ainvoke()
    guarded.pre_hook = lambda: denied()
    with pytest.raises(AgnoError, match="async def"):
        guarded.invoke()
    with pytest.raises(AgnoError, match="async def"):
        await guarded.ainvoke()
    guarded.pre_hook = denied
    with pytest.raises(AgnoError, match="denied"):
        await guarded.ainvoke()
    assert calls == []
    assert (await FunctionCall(function=guarded).aexecute()).status == "success"
    assert calls == ["executed"]


async def test_standalone_cache_is_local_to_the_registered_tool(tmp_path):
    from agno.eval import SearchCase, SearchEval

    class Docs(Toolkit):
        def __init__(self, collection):
            self.collection = collection
            self.calls = 0
            super().__init__(name="docs", tools=[self.search], cache_results=True, cache_dir=str(tmp_path))

        def search(self, query: str):
            self.calls += 1
            return [{"id": self.collection}]

    first, second = Docs("one"), Docs("two")
    assert first.invoke(query="q") == [{"id": "one"}]
    result = await SearchEval(search=second, cases=[SearchCase("q", ["two"])]).arun()
    assert result.results[0].first_rank == 1
    assert await second.ainvoke(query="q") == [{"id": "two"}]
    assert second.invoke(query="q") == [{"id": "two"}]
    assert await first.ainvoke(query="q") == [{"id": "one"}]
    assert first.calls == second.calls == 1


async def test_learning_tools_cannot_write_as_a_previous_user():
    from unittest.mock import AsyncMock

    from agno.learn.config import LearningMode, UserMemoryConfig
    from agno.learn.stores.user_memory import UserMemoryStore

    store = UserMemoryStore(config=UserMemoryConfig(db=Mock(), mode=LearningMode.AGENTIC))
    store.run_memories_update = Mock()
    store.arun_memories_update = AsyncMock()
    (update,) = store.get_tools(user_id="previous")
    (aupdate,) = await store.aget_tools(user_id="previous")
    with pytest.raises(AgnoError, match="bound to a run"):
        Function.from_callable(update).invoke(task="remember something")
    with pytest.raises(AgnoError, match="bound to a run"):
        await Toolkit(tools=[aupdate]).ainvoke(task="remember something")
    store.run_memories_update.assert_not_called()
    store.arun_memories_update.assert_not_called()


@pytest.mark.parametrize("async_mode", [False, True])
async def test_workflow_agent_tool_cannot_rerun_as_the_previous_user(async_mode):
    from agno.db.in_memory import InMemoryDb
    from agno.models.base import Model
    from agno.models.response import ModelResponse
    from agno.workflow import Step, Workflow, WorkflowAgent
    from agno.workflow.types import StepOutput

    class CallsWorkflow(Model):
        def invoke(self, messages, **kwargs):
            if any(message.role == "tool" for message in messages):
                return ModelResponse(role="assistant", content="done")
            function = {"name": "run_workflow", "arguments": '{"query": "first"}'}
            return ModelResponse(role="assistant", tool_calls=[{"id": "1", "type": "function", "function": function}])

        async def ainvoke(self, messages, **kwargs):
            return self.invoke(messages, **kwargs)

        invoke_stream = ainvoke_stream = None

        def _parse_provider_response(self, response, **kwargs):
            return response

        _parse_provider_response_delta = _parse_provider_response

    inputs = []

    def record(step_input):
        inputs.append(step_input.input)
        return StepOutput(content=step_input.input)

    workflow = Workflow(
        name="w",
        db=InMemoryDb(),
        agent=WorkflowAgent(model=CallsWorkflow(id="scripted")),
        steps=[Step(name="record", executor=record)],
        telemetry=False,
    )
    run = dict(input="first", user_id="previous", session_id="s")
    await workflow.arun(**run) if async_mode else workflow.run(**run)
    assert inputs == ["first"]

    (leftover,) = workflow.agent.tools
    with pytest.raises(AgnoError, match="bound to a run"):
        result = await leftover.ainvoke(query="second") if async_mode else leftover.invoke(query="second")
        # The unmarked tool is a generator, so it only runs once consumed.
        [item async for item in result] if async_mode else list(result)
    assert inputs == ["first"]
    (stored,) = workflow.get_session(session_id="s").runs
    assert stored.content == "first"


@pytest.mark.parametrize("async_tool", [False, True])
async def test_execution_failures_keep_the_original_exception(async_tool):
    finished = []
    original = TimeoutError()

    def fail():
        raise original

    async def afail():
        raise original

    lookup = Function(name="lookup", entrypoint=afail if async_tool else fail, post_hook=lambda: finished.append(1))
    with pytest.raises(AgnoError, match="'lookup' failed: TimeoutError") as failure:
        await lookup.ainvoke()
    assert failure.value.__cause__ is original
    assert finished == [1]
    # A managed call still reports the failure instead of raising.
    assert (await FunctionCall(function=lookup).aexecute()).status == "failure"
