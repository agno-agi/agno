"""Find schedule constraints in a Markdown attachment."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.media import File
    from agno.models.anthropic import Claude

    itinerary = (
        Path(__file__).resolve().parents[2] / "99_docs/sdk/setup/data/itinerary.md"
    )
    agent = Agent(model=Claude(id="claude-sonnet-4-6"))

    agent.print_response(
        "On which day and at what time do we meet? How long until the return train?",
        files=[File(filepath=itinerary, mime_type="text/markdown")],
        stream=True,
    )
