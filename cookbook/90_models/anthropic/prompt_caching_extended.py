"""Request a one-hour cache for a shared Claude system message."""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    cookbook = Path(__file__).resolve().parents[2]
    guide = (cookbook / "STYLE_GUIDE.md").read_text(encoding="utf-8")
    overview = (cookbook / "README.md").read_text(encoding="utf-8")
    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-6",
            betas=["extended-cache-ttl-2025-04-11"],
            cache_system_prompt=True,
            extended_cache_time=True,
        ),
        system_message=f"Answer questions using this cookbook guide.\n{guide}\n{overview}",
    )

    for question in (
        "What should I put in the script's main block?",
        "How do I run a cookbook from the repository root?",
    ):
        print(question)
        response = agent.run(question)
        response.raise_for_status()
        print(response.content)
        if response.metrics:
            print("Cache write tokens", response.metrics.cache_write_tokens)
            print("Cache read tokens", response.metrics.cache_read_tokens)
