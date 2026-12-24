"""Give Claude a stable guide and a fresh timestamp for every request.

The callback adds an uncached block after the cached system message.
"""

from datetime import datetime, timezone
from pathlib import Path


def build_request_blocks():
    from agno.models.anthropic import SystemPromptBlock

    timestamp = datetime.now(timezone.utc).isoformat()
    return [
        SystemPromptBlock(
            text=f"Current request time in UTC is {timestamp}.", cache=False
        )
    ]


if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude

    cookbook = Path(__file__).resolve().parents[2]
    guide = (cookbook / "STYLE_GUIDE.md").read_text(encoding="utf-8")
    overview = (cookbook / "README.md").read_text(encoding="utf-8")
    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-5-20250929",
            cache_system_prompt=True,
            system_prompt_blocks=build_request_blocks,
        ),
        system_message=f"Answer using the cookbook guide. Include the UTC request time.\n{guide}\n{overview}",
    )

    for question in (
        "How do I run a cookbook from the repository root?",
        "What should a cookbook test log include?",
    ):
        print(question)
        response = agent.run(question)
        response.raise_for_status()
        print(response.content)
        if response.metrics:
            print("Cache write tokens", response.metrics.cache_write_tokens)
            print("Cache read tokens", response.metrics.cache_read_tokens)
