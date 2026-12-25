"""Serve a local agent alongside the four components hosted on port 7780."""

import uvicorn
from agno.agent import Agent, RemoteAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import RemoteTeam
from agno.workflow import RemoteWorkflow
from fastapi import FastAPI


def app() -> FastAPI:
    upstream = "http://127.0.0.1:7780"
    local = Agent(
        id="gateway-agent",
        name="Local Guide",
        model="openai:gpt-6.1-terra",
        instructions="""\
Explain why teams use gateways.
Use one concrete example in your answer.
""",
        db=SqliteDb(id="gateway-local", db_file="tmp/native_gateway.db"),
    )
    return AgentOS(
        id="api-gateway",
        agents=[
            local,
            RemoteAgent(base_url=upstream, agent_id="assistant-agent"),
            RemoteAgent(base_url=upstream, agent_id="researcher-agent"),
        ],
        teams=[RemoteTeam(base_url=upstream, team_id="research-team")],
        workflows=[RemoteWorkflow(base_url=upstream, workflow_id="qa-workflow")],
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
