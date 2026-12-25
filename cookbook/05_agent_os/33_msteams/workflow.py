"""
Serve a Sequential Workflow on Microsoft Teams
==============================================

Run a two-step research-then-writing Workflow in a Teams personal chat, with
SQLite-backed workflow history available to later runs.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/workflow.py
Try in Teams: Ask "Research passkeys for SaaS apps and write a short adoption brief."
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Workflow
from agno.workflow.step import Step
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.msteams import MSTeams
    from agno.tools.websearch import WebSearchTools

    if not getenv("MICROSOFT_APP_ID", "").strip():
        raise ValueError("Set MICROSOFT_APP_ID before starting the Teams server.")

    db = SqliteDb(
        id="msteams-workflow-db",
        db_file="tmp/msteams_workflow.db",
    )

    researcher = Agent(
        id="msteams-workflow-researcher",
        name="Workflow Researcher",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        instructions="""\
Find current, credible sources for the requested topic.
Return concise findings with source links for the next step.
""",
    )

    writer = Agent(
        id="msteams-workflow-writer",
        name="Workflow Writer",
        model="openai:gpt-6.1-terra",
        instructions="""\
Turn the previous step's findings into a short brief for Teams.
Preserve source links and distinguish facts from recommendations.
""",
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
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
