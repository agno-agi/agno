"""Serve the same published pages through an Agent and MCP."""

from os import environ
from sys import argv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.knowledge.page import CompactPageSearch
from agno.os import AgentOS, MCPConfig

db = PostgresDb(db_url=environ["DB_URL"])
docs = DocsKnowledge(
    db=db,
    url=environ["DOCS_URL"],
    namespace="manual",
    files_table="manual_files",
    vectors_table="manual_vectors",
)

search = CompactPageSearch(score_precision=3, max_output_bytes=24_000)
tools = [
    *docs.get_tools(
        page_results=True,
        transport="shared",
        page_output=search,
        tool_name="search_manual",
    ),
    docs.filesystem.tools(transport="shared", tool_name="browse_manual"),
]
agent = Agent(
    name="Manual Assistant",
    model="openai:gpt-6.1-terra",
    db=db,
    instructions="""Answer from the supplied pages and cite their URLs.
    Use search_manual for missing details and browse_manual to check exact names or read a full page.""",
    tools=tools,
    context=docs.context(
        page_output=search, include_previous_query=True, expand_pages=True
    ),
)
agent_os = AgentOS(
    db=db, agents=[agent], mcp=MCPConfig(tools=tools, default_tools=False)
)
app = agent_os.get_app()

if __name__ == "__main__":
    if "--refresh" in argv:
        print(docs.refresh())
    else:
        agent_os.serve(app=app)
