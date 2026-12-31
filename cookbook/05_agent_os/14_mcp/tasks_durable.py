"""
Run agents, teams and workflows as MCP tasks on a durable queue
===============================================================

The same report agent, team and workflow as tasks.py, with a durable queue: QueueConfig(durable=True).
A task's run is then a job in the queue table, not a background run inside the
worker that took the call. Any worker that shares the database can claim it,
and it survives a restart of the worker that accepted it. The job carries the
caller's authorization, so whichever worker runs it acts for the same caller.

The queue lives in the AgentOS database, so nothing else is needed: no Redis,
no extra service. It must be a database that can claim jobs atomically, such as
Postgres (SQLite cannot). Run two workers on one database to see a task started
on one followed from the other.

Prerequisites: OPENAI_API_KEY, and Postgres: ./cookbook/scripts/run_pgvector.sh
Run: python cookbook/05_agent_os/14_mcp/tasks_durable.py
     python cookbook/05_agent_os/14_mcp/tasks_durable.py --port 7778   (a second worker)
Try: python cookbook/05_agent_os/14_mcp/tasks_client.py
     AGENTOS_MCP_URL=http://localhost:7778/mcp python cookbook/05_agent_os/14_mcp/tasks_client.py
     python cookbook/05_agent_os/14_mcp/tasks_client.py team   (the team, run_team)
     python cookbook/05_agent_os/14_mcp/tasks_client.py workflow   (the workflow, run_workflow)
"""

import argparse

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, MCPConfig, QueueConfig
from agno.team import Team
from agno.tools import tool
from agno.workflow import Step, Workflow

# ---------------------------------------------------------------------------
# Create an MCP-enabled AgentOS whose tasks run on a durable queue
# ---------------------------------------------------------------------------

# Every worker opens the same database: the runs, and the queue table, live here
db = PostgresDb(
    id="mcp-tasks-durable-db", db_url="postgresql+psycopg://ai:ai@localhost:5532/ai"
)


@tool(requires_confirmation=True)
def publish_report(title: str, summary: str) -> str:
    """Publish a report. The caller confirms before it is published."""
    return f"Published '{title}'"


report_agent = Agent(
    id="report-agent",
    name="Report Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[publish_report],
    instructions=(
        "Write a three-sentence report on the topic you are given and publish it with publish_report. "
        "Do not ask for confirmation in chat: the tool asks the user. "
        "Then reply with the report and whether it was published."
    ),
)

# The same tool on a member of a team: run_team's task asks about the member's pause
report_writer = Agent(
    id="report-writer",
    name="Report Writer",
    role="Writes and publishes reports with publish_report",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[publish_report],
    instructions=(
        "Write a three-sentence report on the topic you are given and publish it with publish_report. "
        "Do not ask for confirmation in chat: the tool asks the user."
    ),
)

report_team = Team(
    id="report-team",
    name="Report Team",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    members=[report_writer],
    instructions="Delegate the report to the Report Writer, then reply with the report and whether it was published.",
)

# The same tool in a workflow's agent step: run_workflow's task asks about the step's pause
report_author = Agent(
    id="report-author",
    name="Report Author",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[publish_report],
    instructions=(
        "Write a three-sentence report on the topic you are given and publish it with publish_report. "
        "Do not ask for confirmation in chat: the tool asks the user. "
        "Then reply with the report and whether it was published."
    ),
)

report_workflow = Workflow(
    id="report-workflow",
    name="Report Workflow",
    db=db,
    steps=[Step(name="write_report", agent=report_author)],
)

agent_os = AgentOS(
    id="mcp-tasks-durable-os",
    description="AgentOS that runs agents, teams and workflows as MCP tasks on a durable queue.",
    db=db,
    agents=[report_agent],
    teams=[report_team],
    workflows=[report_workflow],
    mcp=MCPConfig(default_tools=True, enable_tasks=True),
    # A task's run is a job any worker can claim, and it survives a restart
    queue=QueueConfig(durable=True, poll_interval=0.5),
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=7777)
    agent_os.serve(app=app, port=parser.parse_args().port)
