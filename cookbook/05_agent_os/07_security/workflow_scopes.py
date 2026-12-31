"""Give one caller permission to list workflows and another permission to run one."""

from os import environ

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from agno.team import Team
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI

OS_ID = "release-os"


def format_note(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Release note: {step_input.input}")


def app() -> FastAPI:
    editor = Agent(id="editor", model="openai:gpt-6.1-terra")
    reviewers = Team(id="reviewers", members=[editor], model="openai:gpt-6.1-terra")
    release_note = Workflow(
        id="release-note",
        name="Release Note",
        steps=[Step(name="Format note", executor=format_note)],
    )

    # AgentOS checks the token audience before it checks the requested operation.
    agent_os = AgentOS(
        id=OS_ID,
        db=SqliteDb(db_file="tmp/workflow_scopes.db"),
        agents=[editor],
        teams=[reviewers],
        workflows=[release_note],
        authorization=Authorization(
            verification_keys=[environ["JWT_VERIFICATION_KEY"]],
            algorithm="HS256",
            audience=OS_ID,
            verify_audience=True,
        ),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
