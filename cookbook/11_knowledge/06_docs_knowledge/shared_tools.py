"""Publish a manual once and share its search and browse tools with an agent and MCP."""

import asyncio
from argparse import ArgumentParser
from os import environ
from shlex import quote

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.eval import SearchCase, SearchEval
from agno.knowledge import DocsKnowledge, SearchResultFormat
from agno.os import AgentOS, MCPConfig
from fastapi import FastAPI


def manual(db: PostgresDb) -> DocsKnowledge:
    return DocsKnowledge(
        db=db,
        url=environ["DOCS_URL"],
        namespace="manual",
        files_table="manual_files",
        vectors_table="manual_vectors",
        search_result_format=SearchResultFormat(
            score_field="confidence", score_precision=3
        ),
    )


def manual_tools(docs: DocsKnowledge):
    search = docs.search_tool(name="search_manual", title="Search Manual")
    browse = docs.filesystem.tool(name="browse_manual", title="Browse Manual")
    return [search, browse]


def app() -> FastAPI:
    """Serve the published manual without fetching the site."""
    db = PostgresDb(db_url=environ["DB_URL"])
    docs = manual(db)
    tools = manual_tools(docs)
    agent = Agent(
        name="Manual Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""Answer from the supplied pages and cite their URLs.
        Use search_manual for missing details.
        Use browse_manual to check exact names or read a full page.""",
        tools=tools,
        context=docs.context(include_previous_query=True),
    )
    agent_os = AgentOS(
        db=db, agents=[agent], mcp=MCPConfig(tools=tools, default_tools=False)
    )
    return agent_os.get_app()


async def check(docs: DocsKnowledge, query: str, path: str) -> None:
    search, browse = manual_tools(docs)
    result = await search.ainvoke(query=query)
    if result.is_error:
        raise SystemExit(result.content)
    print(result.content)
    page = await browse.ainvoke(command=f"cat {quote(path)}")
    if page.is_error:
        raise SystemExit(page.content)
    print(page.content)
    evaluation = SearchEval(
        search=search,
        cases=[SearchCase(query, [path])],
        match_on="path",
        corpus=docs,
    )
    print((await evaluation.arun()).to_dict())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="Publish the manual")
    mode.add_argument("--check", nargs=2, metavar=("QUESTION", "PATH"))
    args = parser.parse_args()
    if args.refresh or args.check:
        docs = manual(PostgresDb(db_url=environ["DB_URL"]))
        if args.refresh:
            print(docs.refresh())
        else:
            asyncio.run(check(docs, *args.check))
    else:
        import uvicorn

        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
