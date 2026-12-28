"""Compare a Python trace filter with the same search through AgentOS."""

import json
from argparse import ArgumentParser
from contextlib import closing

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.filters import AND, EQ, OR
from agno.os import AgentOS
from fastapi import FastAPI


def trace_store() -> SqliteDb:
    return SqliteDb(id="trace-filtering-db", db_file="tmp/observability_filtering.db")


def app() -> FastAPI:
    news = Agent(
        id="filter-news-agent",
        name="News Summary Agent",
        model="openai:gpt-6.1-terra",
        instructions="Write a short headline for the supplied news.",
    )
    releases = Agent(
        id="filter-release-agent",
        name="Release Summary Agent",
        model="openai:gpt-6.1-terra",
        instructions="Summarize the release note in a sentence.",
    )
    agent_os = AgentOS(
        id="trace-filtering-os",
        db=trace_store(),
        agents=[news, releases],
        tracing=True,
    )
    return agent_os.get_app()


def trace_filter() -> dict:
    return AND(
        EQ("status", "OK"),
        OR(EQ("agent_id", "filter-news-agent"), EQ("agent_id", "filter-release-agent")),
    ).to_dict()


def search() -> None:
    with closing(trace_store()) as db:
        traces, count = db.get_traces(filter_expr=trace_filter())
    print("Matching traces", count)
    for trace in traces:
        print(trace.agent_id, trace.run_id, trace.status)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--search", action="store_true", help="Read matching traces from local SQLite."
    )
    mode.add_argument(
        "--request",
        action="store_true",
        help="Print the JSON body for POST /traces/search.",
    )
    args = parser.parse_args()
    if args.request:
        print(json.dumps({"filter": trace_filter(), "group_by": "run"}, indent=2))
    elif args.search:
        search()
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
