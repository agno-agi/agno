"""Look up the latest stable Agno release with Parallel's public MCP endpoint."""

import asyncio

from agno.agent import Agent
from agno.context.web import ParallelMCPBackend, WebContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    web = WebContextProvider(
        backend=ParallelMCPBackend(),
        model=OpenAIResponses(id="gpt-6.1-terra"),
    )
    try:
        await web.asetup()
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=web.get_tools(),
            instructions=web.instructions(),
        )
        await agent.aprint_response(
            "Use query_web to find the latest stable Agno release. "
            "Cite the official release URL.",
            stream=True,
        )
    finally:
        await web.aclose()


if __name__ == "__main__":
    asyncio.run(main())
