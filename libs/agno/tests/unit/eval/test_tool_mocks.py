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
    return Case("payment", "pay", agent=agent, scorers=[ToolCallScorer(["write"])], **kwargs)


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
                scorers=[ToolCallScorer(["write"], result_predicate=lambda t: "id" in t.result)],
            ),
            Case("two", "pay", mock_tools={"write": "override"}, scorers=[ToolCallScorer(["write"])]),
        ),
        agent=agent,
        mock_tools={"write": {"id": "test"}},
        allow_unmocked_tools=False,
    )
    results = run_cases(suite)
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
    assert rebuilt.cases[0].mock_tools == {"other": "local"}
    assert rebuilt.mock_tools == defaults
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
        scorers=[ToolCallScorer(["write"])],
    )
    result = run_cases([direct])
    assert result.results[0].output == "8", result.to_dict()
    team.model = LocalModel("delegate_task_to_member", {"member_id": "writer", "task": "pay"})
    delegated = Case("member", "pay", team=team, mock_tools={"write": "mock"}, expected_tool_calls=("write",))
    result = run_cases([delegated])
    assert result.results[0].mocked_tools == ("write",), result.to_dict()
    assert result.results[0].error is None
    strict = Case(
        "strict",
        "pay",
        team=team,
        mock_tools={"write": "mock"},
        allow_unmocked_tools=False,
        expected_tool_calls=("write",),
    )
    assert run_cases([strict]).passed == 1
    assert not real


def test_strict_blocks_an_agent_tool_named_like_a_team_tool():
    real = []

    def create_task(amount: int) -> str:
        """Create a task."""
        real.append(amount)
        return "production"

    agent = Agent(id="tasks", model=LocalModel("create_task"), tools=[create_task], telemetry=False)
    row = run_cases([Case("task", "add", agent=agent, criteria="ok", allow_unmocked_tools=False)]).results[0]
    assert "Unexpected unmocked tool: create_task" in row.error
    assert not real


def test_strict_rejects_the_whole_batch(target):
    agent, real = target

    def audit(amount: int) -> str:
        """Audit a payment."""
        real.append(amount)
        return "production"

    class BatchModel(LocalModel):
        def invoke(self, messages, tools=None, **kwargs):
            response = super().invoke(messages, tools, **kwargs)
            if response.tool_calls:
                response.tool_calls.append(
                    {"id": "audit", "type": "function", "function": {"name": "audit", "arguments": '{"amount": 7}'}}
                )
            return response

    agent.model = BatchModel()
    agent.tools = [*agent.tools, audit]
    strict = case(agent, mock_tools={"write": "mock"}, allow_unmocked_tools=False)
    for row in (run_cases([strict]).results[0], asyncio.run(arun_cases([strict])).results[0]):
        assert "Unexpected unmocked tool: audit" in row.error
        assert row.mocked_tools == ()
    token = active_mocks.set(ToolMocks({"write": "mock"}, False))
    try:
        assert "Unexpected unmocked tool: audit" in agent.run("pay").content
    finally:
        active_mocks.reset(token)
    assert not real


@pytest.mark.asyncio
async def test_async_callable_mock_replaces_a_sync_tool(target):
    agent, real = target
    loop = asyncio.get_running_loop()

    class Mock:
        async def __call__(self, amount):
            assert asyncio.get_running_loop() is loop
            return f"mock {amount}"

    row = (await arun_cases([case(agent, mock_tools={"write": Mock()})])).results[0]
    assert row.output == "mock 7", row.to_dict()
    assert not real


@pytest.mark.asyncio
async def test_coroutine_returning_mock_with_an_async_hook(target):
    agent, real = target

    async def hook(function_name, function_call, arguments):
        return await function_call(**arguments)

    async def respond(amount):
        return "mock"

    agent.tool_hooks = [hook]
    results = await arun_cases([case(agent, mock_tools={"write": lambda amount: respond(amount)})])
    assert results.results[0].passed
    assert not real


def test_provider_tool_is_a_case_error(target):
    _, real = target
    hosted = Agent(id="hosted", model=LocalModel(), tools=[{"type": "web_search"}], telemetry=False)
    row = run_cases([case(hosted, mock_tools={"write": "mock"})]).results[0]
    assert "Provider-hosted tools cannot be intercepted" in row.error
    assert not real


@pytest.mark.parametrize("model", ["gemini", "gemini_interactions", "gemini_agent", "openai_deep_research", "claude"])
def test_model_hosted_tool_is_a_case_error(target, model):
    from agno.models.anthropic import Claude
    from agno.models.google import Gemini, GeminiInteractions
    from agno.models.openai import OpenAIResponses

    _, real = target
    hosted = {
        "gemini": Gemini(id="gemini-2.5-flash", api_key="dummy", search=True),
        "gemini_interactions": GeminiInteractions(id="gemini-2.5-flash", api_key="dummy", url_context=True),
        "gemini_agent": GeminiInteractions(agent="deep-research-preview-04-2026", api_key="dummy"),
        "openai_deep_research": OpenAIResponses(id="o4-mini-deep-research", api_key="dummy"),
        "claude": Claude(id="claude-sonnet-4-5", api_key="dummy", skills=[{"type": "anthropic", "skill_id": "pptx"}]),
    }[model]
    row = run_cases([case(Agent(id="hosted", model=hosted, telemetry=False), mock_tools={"write": "mock"})]).results[0]
    assert "Provider-hosted tools cannot be intercepted" in row.error
    assert not real


def test_search_outage_requires_page_knowledge(target):
    from agno.knowledge import Knowledge
    from agno.knowledge.page import SearchUnavailable

    agent, _ = target
    with pytest.raises(ValueError, match="knowledge with pages"):
        case(agent, mock_search=(Knowledge(), SearchUnavailable()))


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
    from agno.os.routers.evals.schemas import EvalSuiteCaseInput

    with pytest.raises(ValueError, match="mock_search"):
        EvalSuiteCaseInput.model_validate(
            dict(name="case", input="q", agent_id="a", criteria="helpful", mock_search="outage")
        )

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
    assert "search_unavailable" not in client.get("/eval-suites").text
    attempted = client.post(url, json={"mock_search": "untrusted"})
    assert attempted.status_code == 422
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


def test_search_outage_covers_context_and_tool_but_keeps_page_reads():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from agno.knowledge import Knowledge
    from agno.knowledge.page import PageFileSystem, PageList, SearchUnavailable
    from agno.scorer import CitationScorer
    from tests.unit.agent.test_tool_execution_toolkit import ScriptedModel
    from tests.unit.knowledge.test_page_filesystem import page

    docs = Knowledge()
    docs.page_store = object()
    docs._aensure_page_setup = AsyncMock(side_effect=AssertionError("real retrieval"))
    docs.list_pages = Mock(return_value=PageList(pages=(page(),)))
    docs.read_page = Mock(return_value=SimpleNamespace(text="available", next_offset=None, revision="one"))
    docs.aread_page = AsyncMock(return_value=docs.read_page.return_value)
    docs.aread_full_page = AsyncMock(return_value="available")
    files = PageFileSystem(knowledge=docs)
    search = docs.search_tool()
    answer = "Available.[1](https://docs.example.com/a)\n\nSources: [A](https://docs.example.com/a)"

    def request(name, **args):
        return ModelResponse(
            role="assistant",
            tool_calls=[{"id": name, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}],
            response_usage=MessageMetrics(),
        )

    class InspectModel(ScriptedModel):
        async def ainvoke_stream(self, messages, **kwargs):
            assert any("error: search_unavailable" in str(m.content) for m in messages if m.role == "user")
            async for chunk in super().ainvoke_stream(messages, **kwargs):
                yield chunk

    model = InspectModel(
        [
            request("search_pages", query="q"),
            request("query_pages", command="cat /a.md"),
            ModelResponse(role="assistant", content=answer, response_usage=MessageMetrics()),
        ]
    )
    agent = Agent(model=model, context=docs.context(), tools=[search, files.tool()], telemetry=False)
    suite = EvalSuite(
        "docs",
        [Case("down", "question", mock_search=SearchUnavailable())],
        agent=agent,
        scorers=[ToolCallScorer(["query_pages"])],
    )
    report = run_cases(suite)
    assert report.passed == 1, report.to_dict()
    run = report.results[0].response
    assert run.tools[0].tool_call_error and "search_unavailable" in run.tools[0].result
    assert "available" in run.tools[1].result
    docs._aensure_page_setup.assert_not_awaited()
    assert "mock_search" not in json.dumps(report.to_dict())
    citations = CitationScorer("https://docs.example.com").inspect(answer)
    assert asyncio.run(citations.aresolve(docs, max_evidence_chars=100))[0]["text"] == "available"


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["success", "error", "timeout", "cancel"])
async def test_targeted_outage_isolation_and_cleanup(end):
    from contextvars import copy_context
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from agno.knowledge import Knowledge
    from agno.knowledge.page import SearchResult, SearchUnavailable
    from agno.run.agent import RunOutput
    from agno.run.base import RunStatus
    from agno.scorer import OutputScorer
    from agno.utils.bounded import BoundedWorkers

    docs, other = Knowledge(), Knowledge()
    for store in (docs, other):
        store.page_store = object()
        store._ensure_page_setup = Mock()
        store._aensure_page_setup = AsyncMock()
        store._pages = Mock(return_value=SimpleNamespace(search=Mock(return_value=SearchResult())))
    entered = asyncio.Event()
    release = asyncio.Event()
    contexts = []

    async def answer(**kwargs):
        contexts.append(copy_context())
        with pytest.raises(SearchUnavailable):
            await docs.asearch_pages("q")
        with pytest.raises(SearchUnavailable):
            await BoundedWorkers(1, "test").run(lambda budget: docs.search_pages("q"), seconds=2)
        assert await other.asearch_pages("q") == SearchResult()
        entered.set()
        await release.wait()
        if end == "error":
            raise ValueError("interrupted")
        yield RunOutput(content="done", status=RunStatus.completed)

    check = Case(
        "outage",
        "question",
        agent=SimpleNamespace(id="a", arun=answer),
        mock_search=(docs, SearchUnavailable()),
        scorers=[OutputScorer(required=["done"])],
        timeout_seconds=1 if end == "timeout" else 10,
    )
    task = asyncio.create_task(arun_cases([check]))
    await asyncio.wait_for(entered.wait(), 3)
    docs._pages.assert_not_called()
    assert await docs.asearch_pages("q") == SearchResult()
    if end == "cancel":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        if end != "timeout":
            release.set()
        row = (await task).results[0]
        assert row.timed_out == (end == "timeout")
        assert row.passed == (end == "success")
    assert contexts[0].run(docs.search_pages, "q") == SearchResult()
    assert await docs.asearch_pages("q") == SearchResult()


def test_repeated_runs_keep_tool_mocks_isolated(target):
    agent, real = target
    report = run_cases([case(agent, mock_tools={"write": "mock"}, allow_unmocked_tools=False)], repeat=3)
    assert report.status == "PASS" and not real
    assert [run.results[0].mocked_tools for run in report.runs] == [("write",)] * 3
    assert report.aggregate["tools"] == {"write": 3}
    assert active_mocks.get() is None
