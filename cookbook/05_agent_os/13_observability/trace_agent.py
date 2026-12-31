"""Follow a news request through the agent, model and Hacker News tool."""

from argparse import ArgumentParser
from contextlib import closing

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.hackernews import HackerNewsTools
from agno.tracing import setup_tracing
from fastapi import FastAPI


def build_agent(db: SqliteDb) -> Agent:
    return Agent(
        db=db,
        id="reporter",
        name="Reporter",
        model="openai:gpt-6.1-terra",
        tools=[HackerNewsTools(enable_get_user_details=False)],
        instructions="""\
Fetch the top three Hacker News stories.
Return their titles and links in the original order.
""",
    )


def trace_store() -> SqliteDb:
    return SqliteDb(id="news-agent-db", db_file="tmp/news_agent.db")


def app() -> FastAPI:
    db = trace_store()
    return AgentOS(agents=[build_agent(db)], db=db, tracing=True).get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run",
        action="store_true",
        help="Print one trace instead of starting AgentOS.",
    )
    args = parser.parse_args()
    if args.run:
        with closing(trace_store()) as db:
            setup_tracing(db=db)
            agent = build_agent(db)
            result = agent.run("Summarize the top three Hacker News stories.")
            result.raise_for_status()
            print(result.content)

            _, total = db.get_traces(agent_id=agent.id, limit=1)
            print("Stored agent traces", total)
            trace = db.get_trace(run_id=result.run_id)
            if trace is None:
                raise RuntimeError("No trace found for this run.")
            print("Trace", trace.trace_id, trace.status)
            spans = db.get_spans(trace_id=trace.trace_id)
            for span in sorted(spans, key=lambda span: span.start_time):
                print(span.name, span.duration_ms, "ms")
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
