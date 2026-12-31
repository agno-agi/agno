"""System and developer messages sent to Converse.

Converse accepts only `user` and `assistant` roles in `messages`. Instructions go in `system`, a list
of blocks that refuses a null or blank text block.
"""

from typing import Any, Dict, List

import pytest

pytest.importorskip("boto3")

from agno.agent import Agent
from agno.models.aws import AwsBedrock
from agno.models.message import Message

INSTRUCTION = "Always answer in French."
RESPONSE = {
    "output": {"message": {"role": "assistant", "content": [{"text": "Bonjour"}]}},
    "stopReason": "end_turn",
    "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
}
STREAM = [
    {"messageStart": {"role": "assistant"}},
    {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "Bonjour"}}},
    {"contentBlockStop": {"contentBlockIndex": 0}},
    {"messageStop": {"stopReason": "end_turn"}},
]


class FakeClient:
    def __init__(self) -> None:
        self.request: Dict[str, Any] = {}

    def converse(self, **kwargs: Any) -> Dict[str, Any]:
        self.request = kwargs
        return RESPONSE

    def converse_stream(self, **kwargs: Any) -> Dict[str, Any]:
        self.request = kwargs
        return {"stream": iter(STREAM)}


class FakeAsyncClient:
    def __init__(self) -> None:
        self.request: Dict[str, Any] = {}

    async def converse(self, **kwargs: Any) -> Dict[str, Any]:
        self.request = kwargs
        return RESPONSE

    async def converse_stream(self, **kwargs: Any) -> Dict[str, Any]:
        self.request = kwargs

        async def chunks():
            for chunk in STREAM:
                yield chunk

        return {"stream": chunks()}


@pytest.fixture
def model() -> AwsBedrock:
    return AwsBedrock(id="amazon.nova-lite-v1:0")


def _agent(role: str, **model_params: Any) -> Agent:
    return Agent(
        model=AwsBedrock(id="amazon.nova-lite-v1:0", **model_params),
        instructions=INSTRUCTION,
        system_message_role=role,
        telemetry=False,
    )


def _assert_instruction_is_in_system(request: Dict[str, Any]) -> None:
    assert request["system"] == [{"text": INSTRUCTION}]
    assert request["messages"] == [{"role": "user", "content": [{"text": "hello"}]}]


@pytest.mark.parametrize("role", ["system", "developer"])
@pytest.mark.parametrize("stream", [False, True])
def test_agent_instructions_are_sent_as_system(role: str, stream: bool):
    client = FakeClient()
    agent = _agent(role, client=client)

    if stream:
        list(agent.run("hello", stream=True))
    else:
        agent.run("hello")

    _assert_instruction_is_in_system(client.request)


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["system", "developer"])
@pytest.mark.parametrize("stream", [False, True])
async def test_agent_instructions_are_sent_as_system_async(role: str, stream: bool):
    client = FakeAsyncClient()
    agent = _agent(role, async_client=client)

    if stream:
        async for _ in agent.arun("hello", stream=True):
            pass
    else:
        await agent.arun("hello")

    _assert_instruction_is_in_system(client.request)


@pytest.mark.parametrize(
    "roles", [("system", "system"), ("system", "developer"), ("developer", "system"), ("developer", "developer")]
)
def test_every_instruction_message_is_kept_in_order(model: AwsBedrock, roles: Any):
    turns, system = model._format_messages(
        [
            Message(role=roles[0], content="first"),
            Message(role="user", content="hello"),
            Message(role=roles[1], content="second"),
        ]
    )

    assert system == [{"text": "first"}, {"text": "second"}]
    assert turns == [{"role": "user", "content": [{"text": "hello"}]}]


@pytest.mark.parametrize("role", ["system", "developer"])
@pytest.mark.parametrize("content", [None, "", " \n", [], [{"text": ""}]])
def test_instruction_message_with_no_text_is_left_out(role: str, content: Any):
    client = FakeClient()
    model = AwsBedrock(id="amazon.nova-lite-v1:0", client=client)

    model.response([Message(role=role, content=content), Message(role="user", content="hello")])

    assert "system" not in client.request
    assert client.request["messages"] == [{"role": "user", "content": [{"text": "hello"}]}]


def test_empty_instruction_message_does_not_drop_the_others(model: AwsBedrock):
    _, system = model._format_messages(
        [Message(role="system", content=INSTRUCTION), Message(role="developer", content=None)]
    )

    assert system == [{"text": INSTRUCTION}]


@pytest.mark.parametrize("role", ["system", "developer"])
def test_cache_point_keeps_its_place_between_instructions(model: AwsBedrock, role: str):
    content: List[Any] = [{"text": "long prefix"}, {"cachePoint": {"type": "default"}}]

    _, system = model._format_messages([Message(role=role, content=content), Message(role=role, content="suffix")])

    assert system == [{"text": "long prefix"}, {"cachePoint": {"type": "default"}}, {"text": "suffix"}]
    assert content == [{"text": "long prefix"}, {"cachePoint": {"type": "default"}}]


@pytest.mark.parametrize("part", ["be brief", {"type": "text", "text": "be brief"}])
def test_text_parts_are_sent_as_converse_text_blocks(model: AwsBedrock, part: Any):
    _, system = model._format_messages([Message(role="developer", content=[part])])

    assert system == [{"text": "be brief"}]


@pytest.mark.parametrize("role", ["system", "developer"])
@pytest.mark.parametrize("part", [{}, 123, {"text": 123}, {"text": ["a"]}])
def test_unusable_part_is_left_out(role: str, part: Any):
    client = FakeClient()
    model = AwsBedrock(id="amazon.nova-lite-v1:0", client=client)

    model.response([Message(role=role, content=[part]), Message(role="user", content="hello")])

    assert "system" not in client.request


def test_unusable_parts_do_not_drop_the_others(model: AwsBedrock):
    _, system = model._format_messages([Message(role="developer", content=[{}, 123, {"text": 123}, INSTRUCTION])])

    assert system == [{"text": INSTRUCTION}]
