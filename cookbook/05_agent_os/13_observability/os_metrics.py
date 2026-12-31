"""Run two agents through AgentOS and inspect their combined usage at /os/metrics."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    researcher = Agent(
        id="metrics-researcher",
        name="Metrics Researcher",
        model="openai:gpt-6.1-terra",
        instructions="Describe one benefit of the requested feature in a sentence.",
    )
    summarizer = Agent(
        id="metrics-summarizer",
        name="Metrics Summarizer",
        model="openai:gpt-6.1-terra",
        instructions="Write a short headline for the supplied text.",
    )
    agent_os = AgentOS(
        id="observability-os-metrics-os",
        db=SqliteDb(db_file="tmp/os_metrics.db"),
        agents=[researcher, summarizer],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
