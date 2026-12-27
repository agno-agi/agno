"""Give a meeting summary a backup model for transient provider failures."""

from agno.agent import Agent

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        fallback_models=["anthropic:claude-sonnet-4-6"],
    )
    result = agent.run(
        "Summarize the change for attendees. The workshop moves to Room 8. "
        "The start time stays at 10 AM."
    )
    result.raise_for_status()
    print(result.content)
