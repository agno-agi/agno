"""Give Sonnet access to an Opus advisor for a geology question."""

from agno.agent import Agent
from agno.models.anthropic import Claude

agent = Agent(
    model=Claude(id="claude-sonnet-4-6", betas=["advisor-tool-2026-03-01"]),
    tools=[
        {
            "type": "advisor_20260301",
            "name": "advisor",
            "model": "claude-opus-4-6",
        }
    ],
)

if __name__ == "__main__":
    reply = agent.run(
        "Explain how granite that formed underground came to stand above Yosemite Valley. "
        "Ask the advisor to check the sequence of events before you answer."
    )
    reply.raise_for_status()
    print(reply.content)
