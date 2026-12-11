"""
Serve a Sequential Workflow on Microsoft Teams
==============================================

Run a two-step research-then-writing Workflow in a Teams personal chat, with
SQLite-backed workflow history available to later runs.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/workflow.py
Try in Teams: Ask "Research passkeys for SaaS apps and write a short adoption brief."
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.msteams import MSTeams
from agno.tools.websearch import WebSearchTools
from agno.workflow import Workflow
from agno.workflow.step import Step

# ---------------------------------------------------------------------------
# Create the Content Workflow Teams AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="msteams-workflow-db",
    db_file="tmp/msteams_workflow.db",
)

researcher = Agent(
    id="msteams-workflow-researcher",
    name="Workflow Researcher",
    model=OpenAIResponses(id="gpt-5.5"),
    tools=[WebSearchTools()],
    instructions=[
        "Find current, credible sources for the requested topic.",
        "Return concise findings with source links for the next step.",
    ],
)

writer = Agent(
    id="msteams-workflow-writer",
    name="Workflow Writer",
    model=OpenAIResponses(id="gpt-5.5"),
    instructions=[
        "Turn the research from the previous step into a concise Teams-ready brief.",
        "Preserve source links and distinguish facts from recommendations.",
    ],
)

content_workflow = Workflow(
    id="msteams-content-workflow",
    name="Teams Content Workflow",
    description="Research a topic, then write a concise brief.",
    db=db,
    steps=[
        Step(name="Research", agent=researcher),
        Step(name="Write", agent=writer),
    ],
    add_workflow_history_to_steps=True,
    num_history_runs=3,
)

agent_os = AgentOS(
    id="msteams-workflow-os",
    description="AgentOS serving a sequential content Workflow through Microsoft Teams.",
    workflows=[content_workflow],
    interfaces=[MSTeams(workflow=content_workflow)],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Content Workflow Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
