"""Run one stored Antigravity interaction in a new remote environment."""

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(
            agent="antigravity-preview-09-2026",
            environment="remote",
        )
    )
    response = agent.run(
        "Write a three-item packing list for a watercolor workshop. "
        "Save it as packing.md in the remote workspace and show the list here."
    )
    response.raise_for_status()
    print(response.content)
