"""Request graphics with a Deep Research report and count the images returned."""

from agno.agent import Agent
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(
            agent="deep-research-preview-04-2026",
            thinking_summaries="auto",
            visualization="auto",
        ),
    )

    result = agent.run(
        "Analyze global semiconductor market trends. Include graphics showing "
        "market share changes over time."
    )
    result.raise_for_status()
    print(result.content)
    print(f"Images returned: {len(result.images or [])}")
