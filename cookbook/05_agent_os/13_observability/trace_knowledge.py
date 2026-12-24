"""Compare a retrieved returns policy with the final answer in a trace."""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.os import AgentOS
from agno.vectordb.pgvector import PgVector, SearchType
from fastapi import FastAPI


def app() -> FastAPI:
    url = getenv("TRACE_POSTGRES_URL")
    if not url:
        raise RuntimeError("Set TRACE_POSTGRES_URL to a dedicated pgvector database.")

    policies = PostgresDb(id="policies", db_url=url)
    knowledge = Knowledge(
        contents_db=policies,
        vector_db=PgVector(
            db_url=url,
            table_name="traced_returns",
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )
    knowledge.insert(
        name="Returns policy",
        text_content="Customers can return unopened items within 30 days of delivery.",
        skip_if_exists=True,
    )
    agent = Agent(
        id="returns",
        name="Returns",
        model="openai:gpt-6.1-terra",
        instructions="""\
Search the knowledge base before answering and quote the relevant policy.
If you cannot find the policy, say so.
""",
        knowledge=knowledge,
        search_knowledge=True,
        db=policies,
    )
    traces = SqliteDb(id="traces", db_file="tmp/returns_traces.db")
    return AgentOS(agents=[agent], db=traces, tracing=True).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
