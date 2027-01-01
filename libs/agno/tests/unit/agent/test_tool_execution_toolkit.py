"""Unit tests for the toolkit a run records on each tool execution."""

from typing import Any, AsyncIterator, Iterator, List, Optional

import pytest

from agno.agent.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.response import ModelResponse, ToolExecution
from agno.run.agent import RunEvent, RunOutput
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.tools.calculator import CalculatorTools
from agno.tools.toolkit import Toolkit


class ScriptedModel(Model):
    """Minimal offline model: answers each call with the next of the given responses."""

    def __init__(self, responses: List[ModelResponse]):
        super().__init__(id="test-model", name="test-model", provider="test")
        self.instructions = None
        self._responses = responses

    def get_instructions_for_model(self, *args, **kwargs):
        return None

    def get_system_message_for_model(self, *args, **kwargs):
        return None

    async def aget_instructions_for_model(self, *args, **kwargs):
        return None

    async def aget_system_message_for_model(self, *args, **kwargs):
        return None

    def parse_args(self, *args, **kwargs):
        return {}

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._responses.pop(0)

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._responses.pop(0)

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._responses.pop(0)

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._responses.pop(0)

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def count_files() -> str:
    """Count the files."""
    return "3 files"


def _responses() -> List[ModelResponse]:
    return [
        ModelResponse(
            role="assistant",
            tool_calls=[
                {"id": "call-add", "type": "function", "function": {"name": "add", "arguments": '{"a": 1, "b": 2}'}},
                {"id": "call-count", "type": "function", "function": {"name": "count_files", "arguments": "{}"}},
            ],
        ),
        ModelResponse(role="assistant", content="done"),
    ]


def _confirmation_agent(db_file: str) -> Agent:
    return Agent(
        model=ScriptedModel(
            [
                ModelResponse(
                    role="assistant",
                    tool_calls=[
                        {"id": "call-count", "type": "function", "function": {"name": "count_files", "arguments": "{}"}}
                    ],
                ),
                ModelResponse(role="assistant", content="done"),
            ]
        ),
        tools=[Toolkit(name="files", tools=[count_files], requires_confirmation_tools=["count_files"])],
        db=SqliteDb(db_file=db_file),
        telemetry=False,
    )


def _client_requirements(paused: RunOutput, toolkit: Optional[str]) -> List[RunRequirement]:
    """The requirements a client sends back: rebuilt from JSON with the given toolkit, as the continue route does."""
    requirements = []
    for requirement in paused.active_requirements:
        tool = requirement.tool_execution.to_dict()
        tool["confirmed"] = True
        tool["toolkit"] = toolkit
        requirements.append(RunRequirement(tool_execution=ToolExecution.from_dict(tool)))
    return requirements


def test_agent_run_stores_the_toolkit_of_each_tool_execution(tmp_path):
    """A tool from a Toolkit records the toolkit's name on its stored tool execution; a plain function records none."""
    calculator = CalculatorTools()
    agent = Agent(
        model=ScriptedModel(_responses()),
        tools=[calculator, count_files],
        db=SqliteDb(db_file=str(tmp_path / "agent.db")),
        telemetry=False,
    )

    run_output = agent.run("add 1 and 2, then count the files", session_id="s")

    stored = agent.get_last_run_output(session_id="s")
    for tools in (run_output.tools, stored.tools):
        assert {tool.tool_name: tool.toolkit for tool in tools} == {"add": "calculator", "count_files": None}
    # The Toolkit's own functions are left as they were.
    assert calculator.functions["add"].owning_toolkit is None


@pytest.mark.asyncio
async def test_agent_arun_stores_the_toolkit_of_each_tool_execution(tmp_path):
    """The async run path records the toolkit's name the same way the sync path does."""
    agent = Agent(
        model=ScriptedModel(_responses()),
        tools=[CalculatorTools(), count_files],
        db=SqliteDb(db_file=str(tmp_path / "agent.db")),
        telemetry=False,
    )

    run_output = await agent.arun("add 1 and 2, then count the files", session_id="s")

    stored = agent.get_last_run_output(session_id="s")
    for tools in (run_output.tools, stored.tools):
        assert {tool.tool_name: tool.toolkit for tool in tools} == {"add": "calculator", "count_files": None}


def test_agent_streamed_run_stores_the_toolkit_of_each_tool_execution(tmp_path):
    """The streamed run path records the toolkit's name on the stored tool executions and on the completed events."""
    agent = Agent(
        model=ScriptedModel(_responses()),
        tools=[CalculatorTools(), count_files],
        db=SqliteDb(db_file=str(tmp_path / "agent.db")),
        telemetry=False,
    )

    events = list(agent.run("add 1 and 2, then count the files", session_id="s", stream=True, stream_events=True))

    completed = {
        event.tool.tool_name: event.tool.toolkit
        for event in events
        if event.event == RunEvent.tool_call_completed.value
    }
    assert completed == {"add": "calculator", "count_files": None}
    stored = agent.get_last_run_output(session_id="s")
    assert {tool.tool_name: tool.toolkit for tool in stored.tools} == {"add": "calculator", "count_files": None}


def test_agent_confirmed_tool_keeps_its_toolkit_and_duration(tmp_path):
    """A confirmed Toolkit tool keeps the toolkit's name and stores its execution duration once the run continues."""
    agent = _confirmation_agent(str(tmp_path / "agent.db"))

    paused = agent.run("count the files", session_id="s")
    assert paused.status == RunStatus.paused
    assert paused.tools[0].toolkit == "files"

    for requirement in paused.active_requirements:
        requirement.confirm()
    resumed = agent.continue_run(run_id=paused.run_id, session_id="s", requirements=paused.requirements)

    assert resumed.status == RunStatus.completed
    stored = agent.get_last_run_output(session_id="s")
    for tools in (resumed.tools, stored.tools):
        assert tools[0].toolkit == "files"
        assert tools[0].result == "3 files"
        assert tools[0].metrics is not None and tools[0].metrics.duration > 0


@pytest.mark.asyncio
async def test_agent_confirmed_tool_keeps_its_toolkit_and_duration_async(tmp_path):
    """A confirmed Toolkit tool keeps the toolkit's name and stores its execution duration on the async path."""
    agent = _confirmation_agent(str(tmp_path / "agent.db"))

    paused = await agent.arun("count the files", session_id="s")
    assert paused.status == RunStatus.paused
    assert paused.tools[0].toolkit == "files"

    for requirement in paused.active_requirements:
        requirement.confirm()
    resumed = await agent.acontinue_run(run_id=paused.run_id, session_id="s", requirements=paused.requirements)

    assert resumed.status == RunStatus.completed
    stored = agent.get_last_run_output(session_id="s")
    for tools in (resumed.tools, stored.tools):
        assert tools[0].toolkit == "files"
        assert tools[0].result == "3 files"
        assert tools[0].metrics is not None and tools[0].metrics.duration > 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("use_async", "client_toolkit"), [(False, "forged"), (True, None)], ids=["sync", "async"])
async def test_agent_continued_tool_keeps_the_stored_toolkit(tmp_path, use_async, client_toolkit):
    """A continued tool keeps the toolkit stored at the pause, whatever toolkit the client's copy carries."""
    agent = _confirmation_agent(str(tmp_path / "agent.db"))

    if use_async:
        paused = await agent.arun("count the files", session_id="s")
        requirements = _client_requirements(paused, client_toolkit)
        resumed = await agent.acontinue_run(run_id=paused.run_id, session_id="s", requirements=requirements)
    else:
        paused = agent.run("count the files", session_id="s")
        requirements = _client_requirements(paused, client_toolkit)
        resumed = agent.continue_run(run_id=paused.run_id, session_id="s", requirements=requirements)

    assert resumed.status == RunStatus.completed
    assert agent.get_last_run_output(session_id="s").tools[0].toolkit == "files"


@pytest.mark.asyncio
@pytest.mark.parametrize("as_team", [False, True])
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("stream", [False, True])
async def test_expected_tool_failure_allows_recovery(tmp_path, as_team, use_async, stream):
    from agno.team import Team
    from agno.tools import ToolResult, tool

    writes = []

    def write() -> ToolResult:
        writes.append("attempt")
        return ToolResult(content="No space left.", is_error=True, mcp_error="Write failed.")

    class Storage(Toolkit):
        def __init__(self):
            super().__init__(name="storage", tools=[self.save])

        @tool
        async def save(self) -> ToolResult:
            return write()

    def fallback() -> ToolResult:
        return ToolResult(content="Guide to failed requests", structured_content={"items": [1]})

    def request(name):
        return ModelResponse(
            role="assistant",
            tool_calls=[{"id": "call-" + name, "type": "function", "function": {"name": name, "arguments": "{}"}}],
        )

    name = "save" if use_async else "write"
    options = dict(
        model=ScriptedModel([request(name), request("fallback"), ModelResponse(role="assistant", content="Recovered")]),
        tools=[Storage() if use_async else write, fallback],
        db=SqliteDb(db_file=str(tmp_path / "run.db")),
        telemetry=False,
    )
    runner = Team(members=[Agent(name="member", model=ScriptedModel([]))], **options) if as_team else Agent(**options)
    kwargs = dict(session_id="s", stream=stream, stream_events=stream)
    if use_async:
        result = runner.arun("save", **kwargs)
        output = [event async for event in result] if stream else await result
    else:
        result = runner.run("save", **kwargs)
        output = list(result) if stream else result

    assert writes == ["attempt"]
    stored = runner.get_last_run_output(session_id="s")
    assert stored.content == "Recovered"
    messages = [msg for msg in stored.messages if msg.role == "tool"]
    assert [(msg.content, msg.tool_call_error) for msg in messages] == [
        ("No space left.", True),
        ("Guide to failed requests", False),
    ]
    if stream:
        (error,) = [e for e in output if e.event.endswith("ToolCallError")]
        assert error.error == "No space left."
        assert error.tool.tool_call_error and error.tool.tool_call_id == "call-" + name
    for run in [stored] if stream else [stored, output]:
        failed, recovered = run.tools
        assert failed.tool_call_error and failed.result == "No space left."
        assert failed.tool_name == name and failed.tool_call_id == "call-" + name
        assert failed.metrics.duration is not None
        assert not recovered.tool_call_error


def test_expected_failure_respects_stop_after_tool_call():
    from agno.tools import ToolResult, tool

    @tool(stop_after_tool_call=True)
    def save() -> ToolResult:
        return ToolResult(content="Out of space", is_error=True)

    request = ModelResponse(
        role="assistant",
        tool_calls=[{"id": "stop", "type": "function", "function": {"name": "save", "arguments": "{}"}}],
    )
    run = Agent(model=ScriptedModel([request]), tools=[save], telemetry=False).run("save")
    assert run.content == "Out of space"
    assert run.tools[0].tool_call_error and run.tools[0].stop_after_tool_call


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.asyncio
async def test_tool_output_validation_is_live_only(use_async):
    from pydantic import BaseModel

    from agno.scorer import ToolCallScorer
    from agno.tools import ToolResult, tool

    class Count(BaseModel):
        count: int

    @tool(output_schema=Count)
    def lookup() -> ToolResult:
        return ToolResult(content="3 files", structured_content={"count": 3})

    request = ModelResponse(
        role="assistant",
        tool_calls=[
            {"id": name, "type": "function", "function": {"name": name, "arguments": "{}"}}
            for name in ("lookup", "count_files")
        ],
    )
    agent = Agent(
        model=ScriptedModel([request, ModelResponse(role="assistant", content="done")]),
        tools=[lookup, count_files],
        telemetry=False,
    )
    run = await agent.arun("count") if use_async else agent.run("count")
    typed, plain = run.tools
    assert typed.result == plain.result == "3 files"
    assert not hasattr(plain, "_validated_output")
    assert "_validated_output" not in typed.to_dict()
    check = ToolCallScorer(expected_tools=["lookup"], validate_results=["lookup"])
    assert check.score(run).passed
    assert not check.score(RunOutput.from_dict(run.to_dict())).passed
    typed.result = "4 files"
    assert not check.score(run).passed


def test_knowledge_budget_survives_two_confirmations(tmp_path):
    from unittest.mock import MagicMock

    from agno.knowledge import IngestionReport, Knowledge
    from agno.tools.knowledge import KnowledgeManagementTools

    db = SqliteDb(db_file=str(tmp_path / "agent.db"))
    kb = Knowledge(name="Docs", db=db, vector_db=MagicMock())
    kb.ingest = MagicMock(return_value=IngestionReport(selected=["https://docs.example.com/a"]))
    tools = KnowledgeManagementTools(kb, max_pages=1, requires_confirmation_tools=["ingest_pages"])
    calls = [
        ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": path,
                    "type": "function",
                    "function": {
                        "name": "ingest_pages",
                        "arguments": '{"urls":["https://docs.example.com/' + path + '"]}',
                    },
                }
            ],
        )
        for path in ("a", "b")
    ]
    agent = Agent(
        model=ScriptedModel([*calls, ModelResponse(role="assistant", content="done")]),
        db=db,
        tools=[tools],
        telemetry=False,
    )
    run = agent.run("Load both pages", session_id="s")
    for _ in range(2):
        assert run.is_paused
        run = agent.continue_run(
            run_id=run.run_id, session_id="s", requirements=_client_requirements(run, "knowledge_management")
        )
    kb.ingest.assert_called_once()
    assert "budget" in run.tools[-1].result


def test_management_tools_keep_the_agents_own_search(tmp_path):
    from unittest.mock import MagicMock

    from agno.knowledge import Knowledge
    from agno.knowledge.document import Document
    from agno.tools.knowledge import KnowledgeManagementTools

    db = SqliteDb(db_file=str(tmp_path / "agent.db"))
    primary = Knowledge(name="Primary", db=db, vector_db=MagicMock())
    primary.search = MagicMock(return_value=[Document(content="From primary")])
    managed = Knowledge(name="Managed", db=db, vector_db=MagicMock())
    call = ModelResponse(
        role="assistant",
        tool_calls=[
            {
                "id": "search",
                "type": "function",
                "function": {"name": "search_knowledge_base", "arguments": '{"query":"find"}'},
            }
        ],
    )
    agent = Agent(
        model=ScriptedModel([call, ModelResponse(role="assistant", content="done")]),
        knowledge=primary,
        tools=[KnowledgeManagementTools(managed)],
        telemetry=False,
    )
    run = agent.run("Search primary")
    primary.search.assert_called_once()
    assert "From primary" in run.tools[0].result
