"""Draft a brief, then use --demo to ask about it in the same workflow session."""

import argparse
import os
from uuid import uuid4

import httpx
import uvicorn
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.workflow import Step, StepInput, StepOutput, Workflow, WorkflowAgent
from fastapi import FastAPI

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")
WORKFLOW_ID = "brief-workflow-agent"


def draft_brief(step_input: StepInput) -> StepOutput:
    """Give the team a release checklist for the requested topic."""
    return StepOutput(
        content=(
            f"Brief topic: {step_input.input}\n"
            "Recommendation: verify the release on a staging server."
        )
    )


def add_next_step(step_input: StepInput) -> StepOutput:
    """Add a concrete task for the release owner."""
    return StepOutput(
        content=f"{step_input.previous_step_content}\nNext step: replay a sample order on staging."
    )


def app() -> FastAPI:
    db = SqliteDb(id="workflow-agent-db", db_file="tmp/workflow_agent.db")
    assistant = WorkflowAgent(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        instructions="""\
Call run_workflow once for a new release brief and return the full brief.
Answer follow-up questions from the saved brief when possible.
""",
        num_history_runs=4,
    )
    workflow = Workflow(
        id=WORKFLOW_ID,
        name="Release brief",
        db=db,
        agent=assistant,
        steps=[
            Step(name="Draft Brief", executor=draft_brief),
            Step(name="Add Next Step", executor=add_next_step),
        ],
    )
    return AgentOS(id="workflow-agent-os", db=db, workflows=[workflow]).get_app()


def send_message(client: httpx.Client, session_id: str, message: str) -> dict:
    """Send one non-streaming chat turn to the WorkflowAgent workflow."""
    response = client.post(
        f"/workflows/{WORKFLOW_ID}/runs",
        data={
            "message": message,
            "stream": "false",
            "session_id": session_id,
        },
    )
    response.raise_for_status()
    result = response.json()
    if result["status"] != "COMPLETED":
        raise RuntimeError(f"WorkflowAgent turn ended with {result['status']}")
    return result


def run_chat_demo() -> None:
    """Execute a new topic and a history-aware follow-up over HTTP."""
    session_id = str(uuid4())
    with httpx.Client(base_url=BASE_URL, timeout=120.0) as client:
        detail_response = client.get(f"/workflows/{WORKFLOW_ID}")
        detail_response.raise_for_status()
        detail = detail_response.json()
        if not detail["workflow_agent"]:
            raise RuntimeError("Workflow detail did not identify the WorkflowAgent")

        first = send_message(
            client,
            session_id,
            "Prepare a release brief for the new checkout page.",
        )
        follow_up = send_message(
            client,
            session_id,
            "What next step did the brief recommend? Answer from our history.",
        )

    print("Session:", session_id)
    print(f"First run: {first['run_id']}")
    print(f"First response: {first['content']}")
    print(f"Follow-up run: {follow_up['run_id']}")
    print(f"Follow-up response: {follow_up['content']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Chat with a server already running on port 7777.",
    )
    args = parser.parse_args()

    if args.demo:
        run_chat_demo()
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
