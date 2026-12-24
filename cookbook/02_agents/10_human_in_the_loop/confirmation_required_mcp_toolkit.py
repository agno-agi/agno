"""Ask before searching Agno documentation through MCP."""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.mcp import MCPTools


async def main() -> None:
    async with MCPTools(
        transport="streamable-http",
        url="https://docs.agno.com/mcp",
        include_tools=["search_agno"],
        requires_confirmation_tools=["search_agno"],
    ) as docs:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=SqliteDb(db_url="sqlite:///:memory:"),
            tools=[docs],
            instructions="Use search_agno once. If declined, skip the search.",
        )
        run = await agent.arun("How do I create a team in Agno?")
        while run.is_paused:
            for request in run.active_requirements:
                if request.needs_confirmation and request.tool_execution:
                    call = request.tool_execution
                    print(call.tool_name, call.tool_args)
                    if input("Allow this call? [y/N] ").strip().lower() == "y":
                        request.confirm()
                    else:
                        request.reject("The user declined this call. Do not retry it.")

            run = await agent.acontinue_run(
                run_id=run.run_id,
                session_id=run.session_id,
                requirements=run.requirements,
            )

        run.raise_for_status()
        print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
