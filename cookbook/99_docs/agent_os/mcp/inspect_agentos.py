"""Ask which agents are available on the local AgentOS MCP server.

Start cookbook/05_agent_os/14_mcp/basic.py with the same private
OS_SECURITY_KEY. Set OPENAI_API_KEY for the client agent.
"""

import asyncio
import os

from agno.agent import Agent
from agno.tools.mcp import MCPTools, StreamableHTTPClientParams


async def main() -> None:
    server = StreamableHTTPClientParams(
        url="http://127.0.0.1:7777/mcp",
        headers={"Authorization": f"Bearer {os.environ['OS_SECURITY_KEY']}"},
    )
    async with MCPTools(
        transport="streamable-http",
        server_params=server,
        include_tools=["get_agentos_config"],
        timeout_seconds=60,
    ) as tools:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[tools],
            instructions="""\
Call get_agentos_config to discover the available agents.
List each agent's name and ID.""",
        )
        await agent.aprint_response("Which agents can I use?", stream=True)


if __name__ == "__main__":
    asyncio.run(main())
