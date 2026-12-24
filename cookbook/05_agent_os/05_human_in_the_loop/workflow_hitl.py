"""Review a release, choose staging and decide whether to accept a change record."""

import argparse
import json
import os
from uuid import uuid4

import httpx
import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import HumanReview, OnReject
from agno.workflow.step import Step
from agno.workflow.types import StepInput, StepOutput, UserInputField
from agno.workflow.workflow import Workflow
from fastapi import FastAPI

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")
WORKFLOW_ID = "release-review-workflow"


def inspect_release(step_input: StepInput) -> StepOutput:
    """Inspect the release supplied as workflow input."""
    release = step_input.input or "unknown release"
    return StepOutput(content=f"Inspected release: {release}")


def choose_environment(step_input: StepInput) -> StepOutput:
    """Read the environment supplied by the workflow continuation."""
    user_input = (
        step_input.additional_data.get("user_input", {})
        if step_input.additional_data
        else {}
    )
    environment = user_input.get("environment", "unset")
    return StepOutput(content=f"Selected environment: {environment}")


def draft_change_record(step_input: StepInput) -> StepOutput:
    """Create the output that the final HITL pause reviews."""
    previous = step_input.previous_step_content or "No environment selected"
    return StepOutput(content=f"Draft change record\n{previous}")


def app() -> FastAPI:
    db = SqliteDb(
        id="workflow-hitl-db",
        db_file="tmp/agent_os_workflow_hitl.db",
    )

    release_workflow = Workflow(
        id=WORKFLOW_ID,
        name="Release Review Workflow",
        db=db,
        steps=[
            Step(
                name="Inspect Release",
                executor=inspect_release,
                human_review=HumanReview(
                    requires_confirmation=True,
                    confirmation_message="Inspect this release now?",
                    on_reject=OnReject.cancel,
                ),
            ),
            Step(
                name="Choose Environment",
                executor=choose_environment,
                human_review=HumanReview(
                    requires_user_input=True,
                    user_input_message="Choose the deployment environment.",
                    user_input_schema=[
                        UserInputField(
                            name="environment",
                            field_type="str",
                            description="Deployment environment",
                            required=True,
                            allowed_values=["staging", "production"],
                        )
                    ],
                ),
            ),
            Step(
                name="Draft Change Record",
                executor=draft_change_record,
                human_review=HumanReview(
                    requires_output_review=True,
                    output_review_message="Approve the drafted change record.",
                    on_reject=OnReject.cancel,
                ),
            ),
        ],
    )

    agent_os = AgentOS(
        id="workflow-hitl-os",
        db=db,
        workflows=[release_workflow],
    )
    return agent_os.get_app()


def review_step(step: dict, decline: bool) -> None:
    name = step["step_name"]
    if name == "Inspect Release" and step.get("requires_confirmation"):
        print("Confirming the release inspection.")
        step["confirmed"] = True
    elif name == "Choose Environment" and step.get("requires_user_input"):
        print("Selecting staging.")
        step["user_input"] = {"environment": "staging"}
        for field in step["user_input_schema"]:
            if field["name"] == "environment":
                field["value"] = "staging"
    elif name == "Draft Change Record" and step.get("requires_output_review"):
        print(step["step_output"]["content"])
        step["confirmed"] = not decline
    else:
        raise RuntimeError(f"Unrecognized review step: {name}")


def review_release(client: httpx.Client, decline: bool) -> None:
    runs = f"/workflows/{WORKFLOW_ID}/runs"
    response = client.post(
        runs,
        data={
            "message": "billing version 4.0.0",
            "session_id": str(uuid4()),
            "stream": "false",
        },
    )
    response.raise_for_status()
    run = response.json()

    for _ in range(3):
        if run["status"] != "PAUSED":
            break
        requirements = run["step_requirements"]
        # The response includes decisions from previous steps.
        pending = [
            step
            for step in requirements
            if step.get("confirmed") is None and not step.get("user_input")
        ]
        if len(pending) != 1:
            raise RuntimeError("This workflow reviews one step at a time.")
        review_step(pending[0], decline)
        response = client.post(
            f"{runs}/{run['run_id']}/continue",
            data={
                "step_requirements": json.dumps(requirements),
                "session_id": run["session_id"],
                "stream": "false",
            },
        )
        response.raise_for_status()
        run = response.json()

    if run["status"] == "PAUSED":
        raise RuntimeError("The release still needs review after three decisions.")
    if run["status"] not in {"COMPLETED", "CANCELLED"}:
        raise RuntimeError(f"Review failed: {run['status']}")
    print(f"Final status: {run['status']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Review a sample release on the local server.",
    )
    parser.add_argument(
        "--decline", action="store_true", help="Reject the change record."
    )
    args = parser.parse_args()
    if args.demo or args.decline:
        with httpx.Client(base_url=BASE_URL, timeout=30) as client:
            review_release(client, args.decline)
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
