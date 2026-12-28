"""Share a book lookup between an agent, a team and an in-memory MCP server."""

import asyncio
from typing import Annotated

from agno.agent import Agent
from agno.os import AgentOS, MCPConfig
from agno.team import Team
from agno.tools import ToolResult, tool
from pydantic import BaseModel, Field


class Book(BaseModel):
    title: str
    shelf: int


catalog = {"atlas": Book(title="World Atlas", shelf=4)}


@tool(title="Find a book", output_schema=Book, annotations={"readOnlyHint": True})
def find_book(name: Annotated[str, Field(min_length=1)]) -> ToolResult:
    """Look up a book by name and tell the reader where to find it."""
    book = catalog.get(name.lower())
    if book is None:
        # A missing book is expected. The model can try another name.
        # Let unexpected exceptions propagate. Never return exception details to readers.
        return ToolResult(content=f"No book named {name}.", is_error=True)

    return ToolResult(
        content=f"{book.title} is on shelf {book.shelf}.", structured_content=book
    )


async def main() -> None:
    from agno.os.mcp import build_mcp_server
    from fastmcp import Client

    tools = [find_book]
    librarian = Agent(name="Librarian", model="openai:gpt-6.1-terra", tools=tools)
    library = Team(
        name="Library", model="openai:gpt-6.1-terra", members=[librarian], tools=tools
    )
    agent_os = AgentOS(
        agents=[librarian],
        teams=[library],
        mcp=MCPConfig(tools=tools, default_tools=False),
    )

    async with Client(build_mcp_server(agent_os)) as client:
        found = await client.call_tool("find_book", {"name": "Atlas"})
        print(found.content[0].text)
        print(found.structured_content)

        missing = await client.call_tool(
            "find_book", {"name": "Almanac"}, raise_on_error=False
        )
        print(missing.content[0].text)
        print("MCP error", missing.is_error)


if __name__ == "__main__":
    asyncio.run(main())
