"""A continued run keeps every tool result of a turn directly after the assistant message that called the tools.

One turn can call a tool that pauses the run and a tool that returns media. The media is added as a user message
before the run pauses, so the paused tool's result has to go before that message. Providers such as Anthropic
reject a conversation where another message splits the tool results of a turn.
"""

import json
from typing import Any, List

import pytest

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.exceptions import RetryAgentRun
from agno.media import Image
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from agno.team import Team
from agno.tools import tool
from agno.tools.function import ToolResult
from agno.tools.user_control_flow import UserControlFlowTools
from agno.tools.user_feedback import UserFeedbackTools

MEDIA_MESSAGE = "The tool call above generated the attached media."


class ScriptedModel(Model):
    """Makes the given tool calls in its first turn, and records the conversation it gets after that."""

    def __init__(self, *calls: Any):
        super().__init__(id="scripted", name="scripted", provider="test")
        self.calls = calls
        self.turn = 0
        self.received: List[Message] = []

    def _next(self, messages: List[Message]) -> ModelResponse:
        self.turn += 1
        if self.turn == 1:
            return ModelResponse(
                role="assistant",
                tool_calls=[
                    {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
                    for call_id, name, args in self.calls
                ],
            )
        self.received = list(messages)
        return ModelResponse(role="assistant", content="done")

    def invoke(self, messages, **kwargs):
        return self._next(messages)

    async def ainvoke(self, messages, **kwargs):
        return self._next(messages)

    def invoke_stream(self, messages, **kwargs):
        yield self._next(messages)

    async def ainvoke_stream(self, messages, **kwargs):
        yield self._next(messages)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


@tool
def get_picture() -> ToolResult:
    """Get a picture."""
    return ToolResult(content="picture", images=[Image(url="https://example.com/a.png")])


@tool(requires_confirmation=True)
def create_product() -> str:
    """Create a product."""
    return "created"


@tool(requires_confirmation=True)
def publish_product() -> str:
    """Publish a product."""
    return "published"


@tool(requires_confirmation=True)
def retry_product() -> str:
    """Ask the model to try again."""
    raise RetryAgentRun("retry", user_message="Try another name")


@tool(external_execution=True)
def run_outside() -> str:
    """Run outside of the agent."""
    return "never called"


@tool(requires_user_input=True, user_input_fields=["name"])
def name_product(name: str) -> str:
    """Name a product."""
    return f"named {name}"


def _confirm(requirement):
    requirement.confirm()


def _reject(requirement):
    requirement.reject()


def _set_result(requirement):
    requirement.set_external_execution_result("ran outside")


def _fill_input(requirement):
    for field in requirement.user_input_schema:
        field.value = "Lamp"


def _select_option(requirement):
    for question in requirement.user_feedback_schema:
        question.selected_options = ["Red"]


GET_USER_INPUT_ARGS = {
    "user_input_fields": [{"field_name": "name", "field_type": "str", "field_description": "The name"}]
}
ASK_USER_ARGS = {
    "questions": [
        {
            "question": "Color?",
            "header": "Color",
            "options": [{"label": "Red"}, {"label": "Blue"}],
            "multi_select": False,
        }
    ]
}

PAUSES = [
    pytest.param(create_product, "create_product", {}, _confirm, "created", id="confirmed"),
    pytest.param(create_product, "create_product", {}, _reject, "rejected", id="rejected"),
    pytest.param(run_outside, "run_outside", {}, _set_result, "ran outside", id="external-execution"),
    pytest.param(name_product, "name_product", {}, _fill_input, "named Lamp", id="user-input"),
    pytest.param(
        UserControlFlowTools(), "get_user_input", GET_USER_INPUT_ARGS, _fill_input, "Lamp", id="get-user-input"
    ),
    pytest.param(UserFeedbackTools(), "ask_user", ASK_USER_ARGS, _select_option, "Red", id="ask-user"),
]

MODES = ["sync", "sync-stream", "async", "async-stream"]


async def _run_and_continue(entity, resolve, mode: str) -> None:
    """Run until the pause, resolve every requirement, and continue in the given mode."""
    run = await entity.arun("go") if mode.startswith("async") else entity.run("go")
    assert run.is_paused
    for requirement in run.active_requirements:
        resolve(requirement)
    kwargs = {"run_id": run.run_id, "session_id": run.session_id, "requirements": run.requirements}
    if mode == "sync":
        entity.continue_run(**kwargs)
    elif mode == "sync-stream":
        list(entity.continue_run(stream=True, **kwargs))
    elif mode == "async":
        await entity.acontinue_run(**kwargs)
    else:
        async for _ in entity.acontinue_run(stream=True, **kwargs):
            pass


def _shape(messages: List[Message]) -> List[Any]:
    """The conversation as tool call ids for tool results, and roles for everything else."""
    return [m.tool_call_id if m.role == "tool" else m.role for m in messages if m.role != "system"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("paused_tool, name, args, resolve, result", PAUSES)
async def test_continued_result_joins_its_turn(paused_tool, name, args, resolve, result, mode):
    model = ScriptedModel(("1", name, args), ("2", "get_picture", {}))
    agent = Agent(model=model, tools=[get_picture, paused_tool], db=InMemoryDb(), telemetry=False)

    await _run_and_continue(agent, resolve, mode)

    assert _shape(model.received) == ["user", "assistant", "2", "1", "user"]
    assert result in str(model.received[-2].content)
    assert model.received[-1].content == MEDIA_MESSAGE


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_team_tool_result_joins_its_turn(mode):
    model = ScriptedModel(("1", "create_product", {}), ("2", "get_picture", {}))
    team = Team(members=[], model=model, tools=[get_picture, create_product], db=InMemoryDb(), telemetry=False)

    await _run_and_continue(team, _confirm, mode)

    assert _shape(model.received) == ["user", "assistant", "2", "1", "user"]
    assert model.received[-1].content == MEDIA_MESSAGE


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", MODES)
async def test_several_continued_results_keep_their_order(mode):
    model = ScriptedModel(("1", "create_product", {}), ("2", "get_picture", {}), ("3", "publish_product", {}))
    tools = [get_picture, create_product, publish_product]
    agent = Agent(model=model, tools=tools, db=InMemoryDb(), telemetry=False)

    await _run_and_continue(agent, _confirm, mode)

    assert _shape(model.received) == ["user", "assistant", "2", "1", "3", "user"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["async", "async-stream"])
async def test_messages_a_tool_adds_stay_after_the_tool_results(mode):
    model = ScriptedModel(("1", "retry_product", {}), ("2", "get_picture", {}), ("3", "create_product", {}))
    tools = [get_picture, retry_product, create_product]
    agent = Agent(model=model, tools=tools, db=InMemoryDb(), telemetry=False)

    await _run_and_continue(agent, _confirm, mode)

    assert _shape(model.received) == ["user", "assistant", "2", "1", "3", "user", "user"]
    assert [m.content for m in model.received[-2:]] == [MEDIA_MESSAGE, "Try another name"]


def test_result_joins_the_latest_turn_when_a_call_id_repeats():
    from agno.agent._tools import _add_tool_results
    from agno.run.messages import RunMessages

    def turn() -> List[Message]:
        return [Message(role="user", content="go"), Message(role="assistant", tool_calls=[{"id": "1"}])]

    messages = [*turn(), Message(role="tool", tool_call_id="1"), *turn(), Message(role="user", content=MEDIA_MESSAGE)]
    run_messages = RunMessages(messages=messages)

    _add_tool_results(run_messages, [Message(role="tool", tool_call_id="1", content="new")])

    assert _shape(run_messages.messages) == ["user", "assistant", "1", "user", "assistant", "1", "user"]
    assert run_messages.messages[5].content == "new"


def test_result_without_its_call_goes_last():
    from agno.agent._tools import _add_tool_results
    from agno.run.messages import RunMessages

    run_messages = RunMessages(messages=[Message(role="user", content="go")])

    _add_tool_results(run_messages, [Message(role="tool", tool_call_id="1", content="new")])

    assert _shape(run_messages.messages) == ["user", "1"]
