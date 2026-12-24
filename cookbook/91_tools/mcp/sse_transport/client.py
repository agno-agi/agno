"""Ask the sample calendar about Friday over legacy SSE."""

import asyncio

from agno.agent import Agent
from agno.tools.mcp import MCPTools


async def main() -> None:
    async with MCPTools(
        transport="sse",
        url="http://127.0.0.1:8001/sse",
    ) as calendar:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[calendar],
            instructions="""Use the calendar tools to answer each question.
Keep dates, times and locations exactly as given.""",
        )
        for question in (
            "Whose birthday is this week?",
            "What is scheduled for Friday?",
        ):
            reply = await agent.arun(question)
            reply.raise_for_status()
            if not reply.tools or any(tool.tool_call_error for tool in reply.tools):
                raise SystemExit("The calendar lookup did not succeed.")
            print(question)
            print(reply.content)


if __name__ == "__main__":
    asyncio.run(main())
