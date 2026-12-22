"""Direct calls use the registered Function and never borrow a previous run."""

import asyncio
from threading import get_ident
from typing import Optional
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
    forged = dict(agent=1, team=1, run_context=stale, ctx=stale, _agno_run_context=stale, fc="other", images=[])
    a, b = await asyncio.gather(inspect_call.ainvoke(text="one", **forged), inspect_call.ainvoke(text="two", **forged))
    assert a is not b and a.function is not b.function
    assert inspect_call._run_context is stale
    assert a.arguments == {"text": "one"} and b.arguments == {"text": "two"}


def test_forwarded_arguments_cannot_supply_runtime_identity():
    @tool
    def forward(**kwargs):
        return kwargs

    assert forward.invoke(agent="a", team="b", run_context="c", _agno_agent="d", fc="e", name="ok") == {"name": "ok"}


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
