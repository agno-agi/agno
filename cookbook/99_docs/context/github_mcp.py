"""Ask a read-only GitHub context provider for recent public Agno pull requests."""

import asyncio
import os

from agno.agent import Agent
from agno.context.mcp import MCPContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise SystemExit("Set GITHUB_TOKEN with read access to the public repository.")

    github = MCPContextProvider(
        server_name="github",
        transport="streamable-http",
        url="https://api.githubcopilot.com/mcp/readonly",
        headers={"Authorization": f"Bearer {token}"},
        mcp_kwargs={"include_tools": ["list_pull_requests"]},
        model=OpenAIResponses(id="gpt-5.4-mini"),
        query_timeout=60,
    )
    try:
        await github.asetup()
        status = await github.astatus()
        if not status.ok:
            raise SystemExit("Check the GitHub connection and token permissions.")

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=github.get_tools(),
            instructions=github.instructions(),
        )
        await agent.aprint_response(
            "Use query_mcp_github to list three recent open pull requests in "
            "agno-agi/agno. Include titles and links.",
            stream=True,
        )
    finally:
        await github.aclose()


if __name__ == "__main__":
    asyncio.run(main())
