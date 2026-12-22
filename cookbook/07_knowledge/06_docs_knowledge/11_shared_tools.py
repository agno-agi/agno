"""Serve the same published pages through an Agent and MCP."""

import asyncio
from os import environ
from sys import argv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.eval import SearchCase, SearchEval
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

page_output = CompactPageSearch(score_field="confidence", score_precision=3)
search = docs.search_tool(
    name="search_manual", title="Search Manual", page_output=page_output
)
browse = docs.filesystem.tool(name="browse_manual", title="Browse Manual")
tools = [search, browse]

agent = Agent(
    name="Manual Assistant",
    model="openai:gpt-6.1-terra",
    db=db,
    instructions="""Answer from the supplied pages and cite their URLs.
    Use search_manual for missing details and browse_manual to check exact names or read a full page.""",
    tools=tools,
    context=docs.context(
        page_output=page_output, include_previous_query=True, expand_pages=True
    ),
)
agent_os = AgentOS(
    db=db, agents=[agent], mcp=MCPConfig(tools=tools, default_tools=False)
)
app = agent_os.get_app()


async def check(query: str, path: str):
    result = await search.ainvoke(query=query)
    print(result.content)
    if result.is_error:
        return
    page = await browse.ainvoke(command=f"cat {path}")
    print(page.content)
    evaluation = SearchEval(
        search=search,
        cases=[SearchCase(query, [path])],
        match_on="path",
        corpus=docs,
    )
    print((await evaluation.arun()).to_dict())


if __name__ == "__main__":
    if "--refresh" in argv:
        print(docs.refresh())
    elif "--check" in argv:
        if len(argv) != 4 or argv[1] != "--check":
            raise SystemExit(
                'Usage: python 11_shared_tools.py --check "question" /site-path'
            )
        asyncio.run(check(argv[2], argv[3]))
    else:
        agent_os.serve(app=app)
