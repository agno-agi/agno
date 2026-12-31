"""Look up the latest stable CPython release with Exa's public MCP endpoint."""

import asyncio

from agno.agent import Agent
from agno.context.web import ExaMCPBackend, WebContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    web = WebContextProvider(
        backend=ExaMCPBackend(),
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
            "Use query_web to find the latest stable CPython release. "
            "Cite the official release URL.",
            stream=True,
        )
    finally:
        await web.aclose()


if __name__ == "__main__":
    asyncio.run(main())
