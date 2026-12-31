"""Keep each agent's sessions separate and send all spans to a shared trace store."""

from argparse import ArgumentParser

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools
from agno.tracing import setup_tracing
from fastapi import FastAPI


def app(batch: bool = False) -> FastAPI:
    news = Agent(
        id="news",
        name="Hacker News",
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools(enable_get_user_details=False)],
        instructions="Fetch the requested top stories and list their titles.",
        db=SqliteDb(id="news", db_file="tmp/news_sessions.db"),
    )
    search = Agent(
        id="search",
        name="Web Search",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        instructions="Search the web and cite one relevant link.",
        db=SqliteDb(id="search", db_file="tmp/search_sessions.db"),
    )
    traces = SqliteDb(id="traces", db_file="tmp/combined_traces.db")
    if batch:
        setup_tracing(
            db=traces,
            batch_processing=True,
            max_queue_size=1024,
            max_export_batch_size=256,
            schedule_delay_millis=3000,
        )

    # With batching, setup_tracing already installed the process-wide exporter.
    return AgentOS(agents=[news, search], db=traces, tracing=not batch).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--batch", action="store_true", help="Export spans in batches.")
    args = parser.parse_args()
    uvicorn.run(app(batch=args.batch), host="127.0.0.1", port=7777)
