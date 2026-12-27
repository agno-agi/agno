"""Repeat a team request and inspect the leader and member response caches."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.team import Team


def cached_model(directory: Path) -> OpenAIResponses:
    return OpenAIResponses(
        id="gpt-6.1-terra", cache_response=True, cache_dir=str(directory)
    )


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder)
        writer = Agent(
            name="Writer",
            id="writer",
            model=cached_model(root / "writer"),
            role="Explain technical topics for new programmers.",
        )
        team = Team(
            name="Writing desk",
            members=[writer],
            model=cached_model(root / "leader"),
            instructions="Delegate the explanation to Writer, then return it with a short title.",
        )
        prompt = (
            "Explain response caching in two sentences using a library as an example."
        )
        for attempt in (1, 2):
            result = team.run(prompt)
            result.raise_for_status()
            print("Attempt", attempt, result.content)
            for role in ("leader", "writer"):
                print(role, "cache files", len(list((root / role).glob("*.json"))))
