"""Find schedule constraints in a Markdown attachment."""

from pathlib import Path

from agno.agent import Agent
from agno.media import File
from agno.models.anthropic import Claude

if __name__ == "__main__":
    itinerary = (
        Path(__file__).resolve().parents[2] / "99_docs/sample_files/itinerary.md"
    )
    agent = Agent(model=Claude(id="claude-sonnet-4-20250514"))

    agent.print_response(
        "When do we meet, and how much time is there before the return train leaves?",
        files=[File(filepath=itinerary, mime_type="text/markdown")],
        stream=True,
    )
