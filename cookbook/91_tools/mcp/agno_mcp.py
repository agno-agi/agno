"""Ask Agno's documentation server how to reuse a conversation."""

import asyncio
import os

from agno.agent import Agent
from agno.tools.mcp import MCPTools


async def main() -> None:
    async with MCPTools(
        transport="streamable-http",
        url="https://docs.agno.com/mcp",
        timeout_seconds=20,
    ) as docs:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[docs],
            tool_call_limit=1,
            instructions="""Search the Agno documentation once and answer from the result.
Include the source link if the result provides one.""",
        )
        result = await agent.arun("How can I reuse an agent session across two runs?")
        result.raise_for_status()
        if not result.tools or result.tools[0].tool_call_error:
            raise SystemExit(
                "No successful tool call. Check the documentation server connection."
            )
        print(result.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY before running this example.")
    asyncio.run(main())
