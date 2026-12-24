"""Ask before searching Agno documentation through MCP."""

import asyncio
from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunContentEvent, RunErrorEvent, RunPausedEvent
from agno.tools.mcp import MCPTools


async def main() -> None:
    # A Docs Agent v2 deployment exposes search_docs instead of search_agno.
    endpoint = getenv("DOCS_MCP_URL")
    search = "search_docs" if endpoint else "search_agno"
    async with MCPTools(
        transport="streamable-http",
        url=endpoint or "https://docs.agno.com/mcp",
        include_tools=[search],
        requires_confirmation_tools=[search],
    ) as docs:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=SqliteDb(db_url="sqlite:///:memory:"),
            tools=[docs],
            instructions=f"Use {search} once. If declined, skip the search.",
        )
        events = agent.arun("How do I create a team in Agno?", stream=True)
        while True:
            paused = None
            async for event in events:
                if isinstance(event, RunContentEvent) and event.content:
                    print(event.content, end="", flush=True)
                elif isinstance(event, RunPausedEvent):
                    paused = event
                elif isinstance(event, RunErrorEvent):
                    raise RuntimeError(event.content)
            print()
            if paused is None:
                break

            for request in paused.active_requirements:
                if request.needs_confirmation and request.tool_execution:
                    call = request.tool_execution
                    print(call.tool_name, call.tool_args)
                    if (
                        await asyncio.to_thread(input, "Allow this call? [y/N] ")
                    ).strip().lower() == "y":
                        request.confirm()
                    else:
                        request.reject("The user declined. Do not retry.")
            events = agent.acontinue_run(
                run_id=paused.run_id,
                session_id=paused.session_id,
                requirements=paused.requirements,
                stream=True,
            )


if __name__ == "__main__":
    asyncio.run(main())
