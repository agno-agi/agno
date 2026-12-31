"""Ask Claude to clear older tool results during a multi-step request.

The model can group tool calls, so the number of edits may vary.
"""

from typing import Literal


def seats_available(studio: Literal["Cedar", "Birch", "Elm"]) -> int:
    """Look up the seats left in one studio. Use Cedar, Birch or Elm."""
    return {"Cedar": 12, "Birch": 18, "Elm": 9}[studio]


if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-5",
            betas=["context-management-2025-06-27"],
            context_management={
                "edits": [
                    {
                        "type": "clear_tool_uses_20250919",
                        "trigger": {"type": "tool_uses", "value": 2},
                        "keep": {"type": "tool_uses", "value": 1},
                    }
                ]
            },
        ),
        tools=[seats_available],
    )

    response = agent.run(
        "Check seats in Cedar, Birch and Elm one at a time. "
        "After each lookup, note whether the studio can host 15 people. "
        "Which studio should I book, and how many seats will be empty?"
    )
    response.raise_for_status()
    print(response.content)
    if response.metrics:
        print("Input tokens", response.metrics.input_tokens)

    edits = []
    for message in response.messages or []:
        context = (message.provider_data or {}).get("context_management")
        if context:
            edits.extend(context.get("applied_edits", []))
    if not edits:
        print("Claude reported no context edits for this run.")
    for edit in edits:
        print("Tool results cleared", edit.get("cleared_tool_uses", 0))
        print("Input tokens cleared", edit.get("cleared_input_tokens", 0))
