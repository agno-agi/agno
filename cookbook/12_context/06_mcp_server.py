"""Give an agent direct access to the time server's tools over standard I/O."""

import asyncio

from agno.agent import Agent
from agno.context import ContextMode
from agno.context.mcp import MCPContextProvider


async def main() -> None:
    clock = MCPContextProvider(
        server_name="time",
        transport="stdio",
        command="uvx",
        args=["mcp-server-time"],
        mode=ContextMode.tools,
    )
    try:
        await clock.asetup()
        status = await clock.astatus()
        if not status.ok:
            raise SystemExit("Check that uvx can start mcp-server-time.")
        print(status.detail)

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=clock.get_tools(),
            instructions=clock.instructions(),
        )
        await agent.aprint_response("What time is it in Tokyo now?", stream=True)
    finally:
        await clock.aclose()


if __name__ == "__main__":
    asyncio.run(main())
