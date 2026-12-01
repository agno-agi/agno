"""A run with an output schema makes every tool strict, and strict mode requires every parameter.

OpenAI Chat, and every OpenAI-compatible model built on it, must get an optional parameter as nullable,
or the model has to invent a value it was told to leave out.
"""

from typing import Optional
from unittest.mock import MagicMock

from pydantic import BaseModel

from agno.agent import Agent
from agno.models.openai.chat import OpenAIChat


def get_component(component_id: str, version: Optional[int] = None) -> str:
    """Read one component.

    Args:
        component_id: The component id.
        version: Stored version, or the latest when left out.
    """
    return component_id


class _Answer(BaseModel):
    answer: str


def test_a_structured_output_run_sends_optional_parameters_as_nullable():
    sent = []

    def create(**kwargs):
        sent.append(kwargs)
        raise RuntimeError("stop after the request is built")

    client = MagicMock()
    client.chat.completions.create.side_effect = create
    model = OpenAIChat(id="gpt-5-mini", api_key="test")
    model.get_client = lambda: client  # type: ignore[method-assign]
    agent = Agent(model=model, tools=[get_component], output_schema=_Answer, telemetry=False)

    agent.run("read component c1")

    (tool,) = sent[0]["tools"]
    function = tool["function"]
    assert function["strict"] is True
    assert function["parameters"]["required"] == ["component_id", "version"]
    assert function["parameters"]["properties"]["version"] == {
        "anyOf": [{"type": "integer"}, {"type": "null"}],
        "description": "Stored version, or the latest when left out.",
    }
