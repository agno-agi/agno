"""Run content holds what the user was shown and what the model answered, nothing else.

Tool and assistant messages are what the model reads. They can hold text the user never saw
(a custom event's repr, a pointer to a stored result, a message a tool attached to stop the run),
so shown tool output is recorded when it is shown, and structured output and secondary models
only ever read the answer.
"""

import asyncio
import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from agno.agent.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.exceptions import StopAgentRun
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.run.agent import CustomEvent
from agno.run.cancel import cancel_run
from agno.team.mode import TeamMode
from agno.team.team import Team
from agno.tools import tool
from agno.tools.function import ToolResult
from tests.unit.run.test_run_content_parity import (
    Answer,
    RecordingModel,
    add_to_cart,
    all_modes,
    assert_content,
    collect,
    confirm_and_continue,
    delegate,
    make_agent,
    make_team,
    observe,
)

stream_modes = pytest.mark.parametrize("use_async", [False, True], ids=["run-stream", "arun-stream"])


# ---------------------------------------------------------------------------
# Shown tool output
# ---------------------------------------------------------------------------


@all_modes
def test_generator_tool_result_is_streamed_when_nothing_else_was_shown(stream: bool, use_async: bool):
    @tool(show_result=True, stop_after_tool_call=True)
    def final_tool() -> Iterator[Any]:
        """Produce the final result."""
        yield ToolResult(content="FINAL RESULT")

    observed = observe(make_agent([{"tool": "final_tool", "args": "{}"}], tools=[final_tool]), stream, use_async)
    assert_content(observed, "FINAL RESULT")
    if stream:
        assert observed.streamed == "FINAL RESULT"


@all_modes
def test_shown_generator_output_is_kept_when_the_tool_then_fails(stream: bool, use_async: bool):
    @tool(show_result=True, stop_after_tool_call=True)
    def flaky() -> Iterator[str]:
        """Yield some output, then fail."""
        yield "PARTIAL RESULT"
        raise RuntimeError("boom")

    observed = observe(make_agent([{"tool": "flaky", "args": "{}"}], tools=[flaky]), stream, use_async)
    assert_content(observed, "PARTIAL RESULT")
    if stream:
        assert observed.streamed == "PARTIAL RESULT"


@dataclass
class ProgressEvent(CustomEvent):
    note: str = ""


@all_modes
def test_custom_events_of_a_shown_generator_tool_are_not_content(stream: bool, use_async: bool):
    @tool(show_result=True)
    def report() -> Iterator[Any]:
        """Build a report."""
        yield "[part one]"
        yield ProgressEvent(note="halfway")
        yield None
        yield "[part two]"

    script = [{"tool": "report", "args": "{}"}, {"content": "Done."}]
    observed = observe(make_agent(script, tools=[report]), stream, use_async)
    assert_content(observed, "[part one][part two]Done.")


@all_modes
def test_a_message_a_tool_attached_to_stop_the_run_is_not_the_answer(stream: bool, use_async: bool):
    def guarded() -> str:
        """A tool that refuses to run."""
        raise StopAgentRun("stopped", agent_message="Stopping execution as permission was not granted.")

    observed = observe(
        make_agent([{"content": "Let me try.", "tool": "guarded", "args": "{}"}], tools=[guarded]), stream, use_async
    )
    assert_content(observed, "Let me try.")


# ---------------------------------------------------------------------------
# Structured output and secondary models read the answer only
# ---------------------------------------------------------------------------


def shown_json_tool() -> Any:
    @tool(show_result=True)
    def get_rows() -> str:
        """Get the rows."""
        return '```json\n{"rows": [1], "name": "from-the-tool"}\n```'

    return get_rows


@all_modes
def test_output_schema_is_parsed_from_the_answer_not_from_shown_tool_output(stream: bool, use_async: bool):
    script = [{"tool": "get_rows", "args": "{}"}, {"content": '{"name": "x"}'}]
    agent = make_agent(script, tools=[shown_json_tool()], output_schema=Answer, use_json_mode=True)
    assert_content(observe(agent, stream, use_async), {"name": "x"})


@all_modes
def test_parser_model_output_is_the_content_when_a_tool_result_was_shown(stream: bool, use_async: bool):
    script = [{"tool": "get_rows", "args": "{}"}, {"content": "The name is x."}]
    parser = RecordingModel([{"content": '{"name": "x"}'}], id="parser")
    agent = make_agent(script, tools=[shown_json_tool()], output_schema=Answer, parser_model=parser)
    assert_content(observe(agent, stream, use_async), {"name": "x"})


@all_modes
def test_output_model_reply_is_the_whole_content_when_a_tool_result_was_shown(stream: bool, use_async: bool):
    script = [{"tool": "get_rows", "args": "{}"}, {"content": "Draft."}]
    output_model = RecordingModel([{"content": "Polished."}], id="output")
    agent = make_agent(script, tools=[shown_json_tool()], output_model=output_model)
    assert_content(observe(agent, stream, use_async), "Polished.")


@all_modes
@pytest.mark.parametrize("kind", ["agent", "team"])
def test_parser_model_reads_the_output_model_reply(stream: bool, use_async: bool, kind: str):
    output_model = RecordingModel([{"content": "The name is x, says the output model."}], id="output")
    parser = RecordingModel([{"content": '{"name": "x"}'}], id="parser")
    kwargs: dict = dict(output_model=output_model, parser_model=parser, output_schema=Answer, db=InMemoryDb())
    model = RecordingModel([{"content": "Draft."}])
    entity = Agent(model=model, **kwargs) if kind == "agent" else Team(members=[], model=model, **kwargs)
    assert_content(observe(entity, stream, use_async), {"name": "x"})
    assert parser.inputs[-1][-1] == ("user", "The name is x, says the output model.")


# ---------------------------------------------------------------------------
# A continued run
# ---------------------------------------------------------------------------


@all_modes
def test_continued_run_content_is_what_the_continuation_wrote(stream: bool, use_async: bool):
    @tool(show_result=True)
    def get_stories() -> str:
        """Get the top stories."""
        return "STORY-TABLE"

    @tool(requires_confirmation=True, show_result=True)
    def delete_file(name: str) -> str:
        """Delete a file."""
        return f"deleted {name}"

    script = [
        {"content": "Fetching.", "tool": "get_stories", "args": "{}"},
        {"content": "Shall I delete it?", "tool": "delete_file", "args": '{"name": "notes"}'},
        {"content": "All done."},
    ]
    agent = make_agent(script, tools=[get_stories, delete_file])
    paused = observe(agent, stream, use_async)
    assert_content(paused, "STORY-TABLEShall I delete it?")
    # What was shown before the pause is not repeated, and the confirmed tool streams nothing
    assert_content(confirm_and_continue(agent, stream, use_async), "All done.")


class NativeReasoner(RecordingModel):
    """A model the reasoning manager treats as a native reasoning model."""

    def __init__(self) -> None:
        super().__init__([{"content": "visible"}], id="deepseek-reasoner")

    def invoke(self, *args: Any, **kwargs: Any) -> ModelResponse:
        self._record(kwargs)
        return ModelResponse(
            role="assistant", content="visible", reasoning_content="THOUGHTS", response_usage=MessageMetrics()
        )

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        self._record(kwargs)
        yield ModelResponse(role="assistant", reasoning_content="THOUGHTS")
        yield ModelResponse(role="assistant", content="visible", response_usage=MessageMetrics())


NativeReasoner.__name__ = "DeepSeek"


@all_modes
def test_reasoning_of_a_paused_run_is_not_content_after_it_continues(stream: bool, use_async: bool):
    @tool(requires_confirmation=True)
    def delete_file(name: str) -> str:
        """Delete a file."""
        return f"deleted {name}"

    script = [{"tool": "delete_file", "args": '{"name": "notes"}'}, {"content": None}]
    agent = make_agent(script, tools=[delete_file], reasoning_model=NativeReasoner())
    observe(agent, stream, use_async)
    assert any("<thinking>" in (m.get_content_string() or "") for m in agent.get_last_run_output().messages)
    assert_content(confirm_and_continue(agent, stream, use_async), None)


def member_with_confirmation() -> Agent:
    @tool(requires_confirmation=True)
    def delete_file(name: str) -> str:
        """Delete a file."""
        return f"deleted {name}"

    script = [
        {"content": "Need to run it.", "tool": "delete_file", "args": '{"name": "notes"}'},
        {"content": "Member final."},
    ]
    return Agent(name="shopper", model=RecordingModel(script, id="member"), tools=[delete_file])


@all_modes
def test_respond_directly_content_after_a_member_pause_is_what_the_leader_wrote(stream: bool, use_async: bool):
    leader = RecordingModel([delegate(), {"content": "Leader final."}], id="leader")
    team = Team(members=[member_with_confirmation()], model=leader, respond_directly=True, db=InMemoryDb())
    observe(team, stream, use_async)
    paused = team.get_last_run_output()
    assert paused.is_paused
    for requirement in paused.requirements:
        requirement.confirm()

    kwargs = dict(run_id=paused.run_id, session_id=paused.session_id, requirements=paused.requirements)
    continue_run = team.acontinue_run if use_async else team.continue_run
    if stream:
        collect(continue_run(stream=True, stream_events=True, **kwargs), use_async)
    elif use_async:
        asyncio.run(continue_run(**kwargs))
    else:
        continue_run(**kwargs)
    assert team.get_last_run_output().content == "Leader final."


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------

TOOLS_ONLY_MEMBER = [{"tool": "add_to_cart", "args": '{"item": "apples"}'}, {"content": None}]


@all_modes
def test_member_that_writes_no_text_hands_over_its_tool_results(stream: bool, use_async: bool):
    team = make_team([delegate("Asking the shopper."), {"content": "Team final."}], member_script=TOOLS_ONLY_MEMBER)
    observe(team, stream, use_async)
    assert [content for role, content in team.model.inputs[-1] if role == "tool"] == ["added apples"]


@all_modes
def test_respond_directly_with_a_member_that_writes_no_text(stream: bool, use_async: bool):
    team = make_team([delegate()], member_script=TOOLS_ONLY_MEMBER, respond_directly=True)
    assert_content(observe(team, stream, use_async), "added apples")


@all_modes
def test_tasks_mode_answer_survives_a_closing_remark(stream: bool, use_async: bool):
    complete = {"content": "The answer is 42.", "tool": "mark_all_complete", "args": json.dumps({"summary": "done"})}
    team = make_team([complete, {"content": "Done."}], mode=TeamMode.tasks)
    assert_content(observe(team, stream, use_async), "The answer is 42.")


# ---------------------------------------------------------------------------
# Cancellation
# ---------------------------------------------------------------------------


class CancelsOnSecondCall(RecordingModel):
    """Cancels its run while the second model call is still thinking, before it writes any text."""

    def invoke_stream(self, *args: Any, **kwargs: Any) -> Iterator[ModelResponse]:
        if self.calls == 1:
            cancel_run("run-to-cancel")
            yield ModelResponse(role="assistant", reasoning_content="thinking")
        yield from super().invoke_stream(*args, **kwargs)


@stream_modes
def test_cancelled_stream_keeps_the_text_written_before_the_cancelled_call(use_async: bool):
    script = [{"content": "Working on it.", "tool": "add_to_cart", "args": '{"item": "apples"}'}, {"content": "Final."}]
    agent = Agent(model=CancelsOnSecondCall(script), tools=[add_to_cart], db=InMemoryDb())
    run = agent.arun if use_async else agent.run
    collect(run("q", stream=True, stream_events=True, run_id="run-to-cancel"), use_async)
    stored = agent.get_last_run_output()
    assert str(stored.status).endswith("cancelled")
    assert stored.content == "Working on it."
