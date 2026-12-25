"""Summarize a paper from its PDF URL in a Gemini interaction."""

from agno.agent import Agent
from agno.media import File
from agno.models.google import GeminiInteractions

if __name__ == "__main__":
    agent = Agent(
        model=GeminiInteractions(id="gemini-3.7-flash"),
    )

    result = agent.run(
        "Summarize this document.",
        files=[
            File(
                url="https://arxiv.org/pdf/1706.03762",
                mime_type="application/pdf",
            )
        ],
    )
    result.raise_for_status()
    print(result.content)
