"""Serve a workflow that drafts and edits a release note."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Step, Workflow
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(id="serving-workflows-db", db_file="tmp/serving_workflows.db")
    drafter = Agent(
        id="release-notes-drafter",
        model="openai:gpt-6.1-terra",
        instructions="""Draft release notes for the changes in the request.
Use a heading and one bullet per change.""",
    )
    editor = Agent(
        id="release-notes-editor",
        model="openai:gpt-6.1-terra",
        instructions="""Edit the draft for clarity without adding features.
Return only the heading and bullets.""",
    )

    workflow = Workflow(
        id="release-notes-workflow",
        name="Release Notes Workflow",
        db=db,
        steps=[
            Step(name="Draft Release Notes", agent=drafter),
            Step(name="Edit Release Notes", agent=editor),
        ],
    )
    agent_os = AgentOS(id="serving-workflows-os", db=db, workflows=[workflow])
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
