"""Give a backup model access to a room lookup that already ran."""

from agno.agent import Agent


def workshop_room() -> str:
    """Return the room assigned to the workshop."""
    print("Looking up the room")
    return "Room 8"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        fallback_models=["anthropic:claude-sonnet-4-6"],
        tools=[workshop_room],
        instructions="""\
Use the workshop room lookup if the room is missing.
If you already have a tool result, use it to answer the question.
""",
    )
    result = agent.run("Where should I go for the workshop?")
    result.raise_for_status()
    print(result.content)
