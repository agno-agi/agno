"""Cache tool definitions and a static guide while leaving a user preference uncached.

Both questions use the same prefix. The provider decides whether the
prefix is long enough to cache.
"""

from pathlib import Path

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.anthropic import Claude, SystemPromptBlock
    from agno.tools.calculator import CalculatorTools

    cookbook = Path(__file__).resolve().parents[2]
    guide = (cookbook / "STYLE_GUIDE.md").read_text(encoding="utf-8")

    # A one-hour cache cannot follow a five-minute tool cache.
    # Set this to False to try one-hour system blocks without a separate tool breakpoint.
    cache_tools = True
    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-5-20250929",
            cache_system_prompt=True,
            extended_cache_time=not cache_tools,
            cache_tools=cache_tools,
            system_prompt_blocks=[
                SystemPromptBlock(
                    text=guide, cache=True, ttl="5m" if cache_tools else "1h"
                ),
                SystemPromptBlock(
                    text="Use short Python examples for this reader.", cache=False
                ),
            ],
        ),
        system_message=(cookbook / "README.md").read_text(encoding="utf-8"),
        tools=[CalculatorTools()],
    )

    for question in (
        "How should I write agent instructions in a cookbook?",
        "If I review 4 scripts a day for 8 days, how many scripts is that? Use the calculator.",
    ):
        print(question)
        response = agent.run(question)
        response.raise_for_status()
        print(response.content)
        if response.metrics:
            print("Cache write tokens", response.metrics.cache_write_tokens)
            print("Cache read tokens", response.metrics.cache_read_tokens)
