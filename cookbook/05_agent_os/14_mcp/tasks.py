"""
Run agents, teams and workflows as MCP tasks
============================================

With MCPConfig(enable_tasks=True), a 2026-07-28 MCP client can run an agent, a
team or a workflow as a task: run_agent, run_team or run_workflow returns a task
id at once, and the client polls tasks/get for the result or calls tasks/cancel
to stop the run.
Nobody holds a call open while it works.

The run is a background run, so it needs a database. With a durable queue
(QueueConfig(durable=True)) it runs on whichever worker claims it; otherwise on
the worker that accepted it. Any worker that shares the database can report on it.

When the run pauses, here for a confirmation, the task asks through tasks/get
and the client answers with tasks/update. A team's task asks about its members'
pauses too, and the question names the member that asks. A workflow's task asks
about its steps and the agents inside them, naming the step.

Prerequisites: OPENAI_API_KEY
Run: python cookbook/05_agent_os/14_mcp/tasks.py
Try: in another terminal, run tasks_client.py
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.config import MCPConfig
from agno.team import Team
from agno.tools import tool
from agno.workflow import Step, Workflow

# ---------------------------------------------------------------------------
# Create an MCP-enabled AgentOS that serves tasks
# ---------------------------------------------------------------------------

db = SqliteDb(id="mcp-tasks-db", db_file="tmp/mcp_tasks.db")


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
    id="mcp-tasks-os",
    description="AgentOS that runs agents, teams and workflows as MCP tasks.",
    db=db,
    agents=[report_agent],
    teams=[report_team],
    workflows=[report_workflow],
    mcp=MCPConfig(default_tools=True, enable_tasks=True),
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
