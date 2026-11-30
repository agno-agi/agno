"""Claude rejects a request whose strict schemas hold more than 16 union-typed parameters.

The strict pass gives an optional parameter a null branch, which is one of those unions, so Claude
receives strict tools without them, as it did before they existed.
"""

from typing import Optional, Union
from unittest.mock import MagicMock

from pydantic import BaseModel

from agno.agent import Agent
from agno.models.anthropic.claude import Claude


def get_component(component_id: str, version: Optional[int] = None, tag: Union[int, str, None] = None) -> str:
    """Read one component.

    Args:
        component_id: The component id.
        version: Stored version, or the latest when left out.
        tag: A tag that already allowed null.
    """
    return component_id


class _Answer(BaseModel):
    answer: str


def test_a_structured_output_run_sends_claude_strict_tools_without_the_added_null_branch():
    sent = []

    def create(**kwargs):
        sent.append(kwargs)
        raise RuntimeError("stop after the request is built")

    client = MagicMock()
    client.messages.create.side_effect = create
    client.beta.messages.create.side_effect = create
    model = Claude(id="claude-sonnet-5-5", api_key="test")
    model.get_client = lambda: client  # type: ignore[method-assign]
    agent = Agent(model=model, tools=[get_component], output_schema=_Answer, telemetry=False)

    agent.run("read component c1")

    (tool,) = sent[0]["tools"]
    assert tool["strict"] is True
    properties = tool["input_schema"]["properties"]
    assert properties["version"] == {"type": "integer", "description": "Stored version, or the latest when left out."}
    assert {"type": "null"} in properties["tag"]["anyOf"]
    assert tool["input_schema"]["required"] == ["component_id", "version", "tag"]
