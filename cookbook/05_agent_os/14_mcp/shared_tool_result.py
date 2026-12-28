"""
Share a tool between an Agent, a Team and MCP
=============================================

Run this example locally without an API key. The in-memory MCP client calls
the same tool you can give to the agent and the team.
"""

import asyncio
from typing import Annotated

from agno.agent import Agent
from agno.os import AgentOS, MCPConfig
from agno.os.mcp import build_mcp_server
from agno.team import Team
from agno.tools import ToolResult, tool
from fastmcp import Client
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Define the tool
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Share the same definition
# ---------------------------------------------------------------------------

tools = [find_book]
librarian = Agent(name="Librarian", tools=tools)
library = Team(name="Library", members=[librarian], tools=tools)
agent_os = AgentOS(
    agents=[librarian], teams=[library], mcp=MCPConfig(tools=tools, default_tools=False)
)


# ---------------------------------------------------------------------------
# Exercise both outcomes without calling a model
# ---------------------------------------------------------------------------


async def main():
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
