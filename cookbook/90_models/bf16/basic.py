"""
BF16 Basic
==========

Minimal bf16.ai agent, run sync, sync + streaming, async, and async + streaming.

Get an API key at https://bf16.ai and export it:
    export BF16_API_KEY=***
"""

import asyncio

from agno.agent import Agent
from agno.models.bf16 import BF16

agent = Agent(
    model=BF16(id="deepseek/deepseek-v4.1-flash-uncensored", reasoning_effort="none"),
    markdown=True,
)


async def main() -> None:
    agent.print_response(
        "Share a two-sentence summary of why prompt caching helps coding agents."
    )
    agent.print_response(
        "List three benefits of 1M-token context windows.", stream=True
    )
    await agent.aprint_response("Give one tip for deterministic JSON tool calling.")
    await agent.aprint_response(
        "Explain Zero Data Retention in one sentence.", stream=True
    )


if __name__ == "__main__":
    asyncio.run(main())
