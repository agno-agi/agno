"""Local model exercising the real Agent and Team streaming tool loop."""

import asyncio
import json
from typing import Annotated

import pytest
from pydantic import Field

from agno.agent import Agent
from agno.eval import Case, EvalSuite, arun_cases, run_cases
from agno.models.base import Model
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.scorer import ToolCallScorer
from agno.team import Team
from agno.tools import Function, FunctionCall, ToolResult, tool
from agno.tools._mocks import ToolMocks, active_mocks


class LocalModel(Model):
    def __init__(self, name="write", args=None, count=1):
        super().__init__(id="test", name="test", provider="test")
        self.tool_name = name
        self.args = args if args is not None else {"amount": "7"}
        self.count = count

    def invoke(self, messages, tools=None, **kwargs):
        results = [m for m in messages if m.role == "tool"]
        if results:
            return ModelResponse(role="assistant", content=str(results[-1].content), response_usage=MessageMetrics())
        if self.tool_name == "write":
            fn = next(t["function"] for t in tools if t["function"]["name"] == "write")
            assert fn["parameters"]["properties"]["amount"]["type"] == "integer"
            assert "Record" in fn["description"]
        return ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": str(i),
                    "type": "function",
                    "function": {"name": self.tool_name, "arguments": json.dumps(self.args)},
                }
                for i in range(self.count)
            ],
            response_usage=MessageMetrics(),
        )

    async def ainvoke(self, *args, **kwargs):
        return self.invoke(*args, **kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self.invoke(*args, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response, **kwargs):
        return response


@pytest.fixture
def target():
    real = []

    def write(amount: Annotated[int, Field(gt=0)]) -> str:
        """Record a payment."""
        real.append(amount)
        return "production"

    return Agent(id="writer", model=LocalModel(), tools=[write], telemetry=False), real


def case(agent, **kwargs):
    return Case("payment", "pay", agent=agent, scorer=ToolCallScorer(["write"]), **kwargs)


def test_inheritance_and_parallel(target):
    agent, real = target
    agent.model.count = 2
    suite = EvalSuite(
        "s",
        (
            Case(
                "one",
                "pay",
                expected_tool_calls=("write",),
                scorer=ToolCallScorer(["write"], result_predicate=lambda t: "id" in t.result),
            ),
            Case("two", "pay", mock_tools={"write": "override"}, scorer=ToolCallScorer(["write"])),
        ),
        agent=agent,
        mock_tools={"write": {"id": "test"}},
        allow_unmocked_tools=False,
    )
    results = run_cases(suite.cases)
    assert results.passed == 2, results.to_dict()
    assert results.results[1].output == "override"
    assert results.results[0].mocked_tools == ("write", "write")
    assert not real


def test_reused_cases_preserve_mock_overrides_and_strict_policy(target):
    from dataclasses import replace

    agent, real = target
    original = Case("payment", "pay", mock_tools={"other": "local"}, allow_unmocked_tools=False)
    defaults = {"other": "default", "write": "mock"}
    suite = EvalSuite("s", [original], agent=agent, mock_tools=defaults, scorers=[ToolCallScorer(["write"])])
    strict = EvalSuite("strict", [original], agent=agent, scorers=[ToolCallScorer(["write"])])
    rebuilt = replace(suite, cases=suite.select(name="payment"))
    assert rebuilt.cases[0].mock_tools == {"other": "local", "write": "mock"}
    assert rebuilt.cases[0].mock_tools is not suite.cases[0].mock_tools
    assert rebuilt.cases[0].allow_unmocked_tools is False
    assert original.mock_tools == {"other": "local"} and defaults["other"] == "default"
    assert run_cases(rebuilt).results[0].output == "mock"
    assert "Unexpected unmocked tool: write" in run_cases(strict).results[0].error
    assert not real


@pytest.mark.asyncio
async def test_concurrent_production_and_cancel(target):
    agent, real = target
    entered = asyncio.Event()
    release = asyncio.Event()

    async def mock(amount):
        assert amount == 7
        entered.set()
        await release.wait()
        return "mock"

    evaluation = case(agent, mock_tools={"write": mock})
    task = asyncio.create_task(arun_cases([evaluation]))
    await asyncio.wait_for(entered.wait(), 5)
    prod = await agent.arun("pay")
    assert prod.content == "production"
    release.set()
    assert (await task).results[0].output == "mock"
    entered.clear()
    release.clear()
    task = asyncio.create_task(arun_cases([evaluation]))
    await asyncio.wait_for(entered.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await agent.arun("pay")).content == "production"
    assert real == [7, 7]


def test_failure_strict_and_bad_argument(target):
    agent, real = target
    errors = run_cases(
        [
            case(agent, mock_tools={"write": ToolResult(content="failed", is_error=True)}),
            case(agent, allow_unmocked_tools=False),
        ]
    )
    assert errors.results[0].response.tools[0].tool_call_error
    assert "Unexpected unmocked tool: write" in errors.results[1].error
    agent.model.args = {"amount": -1}
    assert run_cases([case(agent, mock_tools={"write": "ok"})]).failed == 1
    assert not real


def test_team_and_delegation(target):
    agent, real = target
    team = Team(members=[agent], tools=agent.tools, model=LocalModel(), telemetry=False)
    direct = Case(
        "direct",
        "pay",
        team=team,
        mock_tools={"write": lambda amount: str(amount + 1)},
        scorer=ToolCallScorer(["write"]),
    )
    result = run_cases([direct])
    assert result.results[0].output == "8", result.to_dict()
    team.model = LocalModel("delegate_task_to_member", {"member_id": "writer", "task": "pay"})
    delegated = Case("member", "pay", team=team, mock_tools={"write": "mock"}, expected_tool_calls=("write",))
    result = run_cases([delegated])
    assert result.results[0].mocked_tools == ("write",), result.to_dict()
    assert not real


def test_cache_hooks_and_repeated_calls(tmp_path):
    calls = []

    def hook(function_name, function_call, arguments):
        calls.append(function_name)
        return function_call(**arguments)

    @tool(cache_results=True, cache_dir=str(tmp_path), tool_hooks=[hook])
    def write(amount: int):
        calls.append("real")
        return "real"

    def run():
        return FunctionCall(function=write, arguments={"amount": "1"}).execute().result

    assert run() == "real"
    token = active_mocks.set(ToolMocks({"write": lambda amount: amount + 1}, False))
    try:
        assert run() == run() == 2
    finally:
        active_mocks.reset(token)
    assert run() == "real"
    assert calls == ["write", "real", "write", "write", "write"]


@pytest.mark.parametrize("flag", ["requires_confirmation", "external_execution", "requires_user_input"])
def test_deferred_and_protected_fail_closed(flag):
    from agno.run.authorization import requires_permission

    @requires_permission("mail", "send")
    def send():
        raise AssertionError

    fn = Function.from_callable(send)
    token = active_mocks.set(ToolMocks({"send": "ok"}, True))
    try:
        with pytest.raises(ValueError, match="protected"):
            FunctionCall(function=fn).execute()
        setattr(fn, flag, True)
        with pytest.raises(ValueError, match="defer"):
            FunctionCall(function=fn).execute()
    finally:
        active_mocks.reset(token)


@pytest.mark.asyncio
async def test_timeout_async_tool_and_recovery(target):
    agent, real = target

    async def write(amount: int):
        """Record a payment."""
        real.append(amount)
        return "done"

    agent.tools = [write]

    async def slow(amount):
        await asyncio.sleep(60)

    results = await arun_cases(
        [case(agent, mock_tools={"write": slow}, timeout_seconds=1), case(agent, mock_tools={"write": "done"})]
    )
    assert results.results[0].timed_out
    assert results.results[1].passed
    assert not real
    assert (await agent.arun("pay")).content == "done"
    assert real == [7]


def test_agent_os_registered_python_mocks(target):
    from fastapi.testclient import TestClient

    from agno.db.in_memory import InMemoryDb
    from agno.os import AgentOS

    agent, real = target
    agent.db = InMemoryDb()

    def private_mock(amount):
        return "registered"

    suite = EvalSuite(
        "payments",
        [Case("payment", "pay")],
        agent=agent,
        scorers=[ToolCallScorer(["write"])],
        mock_tools={"write": private_mock},
    )
    client = TestClient(AgentOS(agents=[agent], db=agent.db, evals=[suite]).get_app())
    assert "mock" not in client.get("/eval-suites").text
    url = "/eval-suites/payments/runs"
    response = client.post(url, json={"mock_tools": {"write": "http"}})
    if response.status_code == 422:
        response = client.post(url, json={})
    assert response.status_code == 200, response.text
    data = response.json()["eval_data"]["cases"][0]
    assert data["output"] == "registered" and data["mocked_tools"] == ["write"]
    assert "private_mock" not in response.text
    assert not real


def test_decorated_tool_validates_before_mock():
    @tool(name="report")
    def submit(path: str, feedback: Annotated[str, Field(min_length=5)]) -> ToolResult:
        raise AssertionError("should not be reached")

    agent = Agent(model=LocalModel("report", {"path": "/first", "feedback": "broken"}), tools=[submit], telemetry=False)
    check = Case("report", "q", agent=agent, mock_tools={"report": "filed"}, expected_tool_calls=("report",))
    assert run_cases([check]).passed == 1
    agent.model.args["feedback"] = "bad"
    assert run_cases([check]).failed == 1
