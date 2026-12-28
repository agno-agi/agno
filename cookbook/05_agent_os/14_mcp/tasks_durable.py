"""Run report tasks on a durable queue shared by AgentOS workers."""

import os
from argparse import ArgumentParser

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, MCPConfig, QueueConfig
from agno.team import Team
from agno.tools import tool
from agno.workflow import Step, Workflow
from fastapi import FastAPI


@tool(requires_confirmation=True)
def publish_report(title: str, summary: str) -> str:
    """Simulate publication after the user approves the title and summary."""
    return f"Simulated publication of '{title}': {summary}"


def create_app() -> FastAPI:
    db_url = os.getenv("MCP_TASKS_DB_URL")
    if not db_url:
        raise ValueError(
            "Set MCP_TASKS_DB_URL to a dedicated PostgreSQL database for both workers."
        )
    db = PostgresDb(id="mcp-tasks-durable-db", db_url=db_url)
    instructions = """\
Draft a three-sentence report on the requested topic.
Call publish_report once with the title and summary. The tool asks for approval.
Return the report and say whether the simulated publication was approved or declined."""

    reporter = Agent(
        id="report-agent",
        name="Report Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[publish_report],
        tool_call_limit=1,
        instructions=instructions,
    )
    writer = Agent(
        id="report-writer",
        name="Report Writer",
        role="Drafts reports and requests approval for publication.",
        model="openai:gpt-6.1-terra",
        tools=[publish_report],
        tool_call_limit=1,
        instructions=instructions,
    )
    team = Team(
        id="report-team",
        name="Report Team",
        model="openai:gpt-6.1-terra",
        db=db,
        tool_call_limit=1,
        members=[writer],
        instructions="""\
Delegate once to the Report Writer. Let its tool ask for approval.
Relay the report and the simulated publication decision.""",
    )

    author = Agent(
        id="report-author",
        name="Report Author",
        model="openai:gpt-6.1-terra",
        tools=[publish_report],
        tool_call_limit=1,
        instructions=instructions,
    )
    report_workflow = Workflow(
        id="report-workflow",
        name="Report Workflow",
        db=db,
        steps=[Step(name="write_report", agent=author)],
    )

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-tasks-durable-os",
        db=db,
        agents=[reporter],
        teams=[team],
        workflows=[report_workflow],
        mcp=MCPConfig(default_tools=True, enable_tasks=True),
        # Any worker on the same database can claim a queued task.
        queue=QueueConfig(durable=True, poll_interval=0.5),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=7777)
    args = parser.parse_args()
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=args.port)
