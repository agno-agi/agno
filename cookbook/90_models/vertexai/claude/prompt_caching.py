"""Compare Claude cache writes and reads with a shared system message."""

from pathlib import Path

from agno.agent import Agent
from agno.models.vertexai.claude import Claude

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    guide = (cookbook / "STYLE_GUIDE.md").read_text(encoding="utf-8")
    overview = (cookbook / "README.md").read_text(encoding="utf-8")
    agent = Agent(
        model=Claude(id="claude-sonnet-4-6", cache_system_prompt=True),
        system_message=f"Answer questions using this cookbook guide.\n{guide}\n{overview}",
    )

    for question in (
        "What should I put in the script's main block?",
        "How do I run a cookbook from the repository root?",
    ):
        response = agent.run(question)
        response.raise_for_status()
        print(response.content)
        if response.metrics:
            print("Cache write tokens", response.metrics.cache_write_tokens)
            print("Cache read tokens", response.metrics.cache_read_tokens)
