"""Look up the latest CPython release with the Parallel SDK."""

import asyncio

from agno.agent import Agent
from agno.context.web import ParallelBackend, WebContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    web = WebContextProvider(
        backend=ParallelBackend(),
        model=OpenAIResponses(id="gpt-6.1-terra"),
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=web.get_tools(),
        instructions=web.instructions(),
    )
    await agent.aprint_response(
        "What is the latest stable CPython release? Cite the official release URL.",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
