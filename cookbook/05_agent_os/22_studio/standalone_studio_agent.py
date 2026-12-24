"""Publish two versions of a math tutor and build a review workflow.

Use --workflow-only to try the direct Python example without a model call.
Both examples keep components in a local SQLite database.
"""

import argparse
import json
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIResponses
from agno.registry import Registry
from agno.run.base import RunStatus
from agno.tools.calculator import CalculatorTools
from agno.tools.studio import StudioTools

DB_DIR = Path(__file__).parent / "tmp"


def publish_tutor(studio: StudioTools, db: SqliteDb) -> None:
    """Let Claude compose and preview a tutor. Inspect what was actually published."""
    builder = Agent(
        name="Tutor Builder",
        model=Claude(id="claude-sonnet-4-6"),
        tools=[studio],
        instructions="""\
Use the registry to find Claude and the calculator.
Validate each draft before publishing. Report any failure and stop.
Only edit the tutor created for this request.
""",
        tool_call_limit=14,
        db=db,
    )
    component_id = f"studio-math-tutor-{uuid4().hex[:8]}"
    owner = f"author-{uuid4().hex}"
    response = builder.run(
        f"""\
Create a draft named '{component_id}' with that ID. Use claude-sonnet-4-6
and calculator to teach arithmetic step by step. Preview version 1 with
'What is 6 times 7?' and publish it if the preview succeeds.
Revise the instructions to explain each intermediate result and publish
the revision. Summarize what changed between versions.
""",
        user_id=owner,
    )
    if response.status != RunStatus.completed:
        raise RuntimeError(
            f"Tutor creation stopped with status {response.status.value}."
        )

    component = db.get_component(component_id, user_id=owner)
    if not component or component.get("user_id") != owner:
        raise RuntimeError("Could not find a tutor owned by this author.")
    if component.get("current_version") is None:
        raise RuntimeError(
            "The tutor has no published version. Inspect its draft before retrying."
        )
    print("Tutor:", component_id, "Author:", owner)
    print("Current version:", component.get("current_version"))
    for version in db.list_configs(component_id, include_config=False):
        print("Version", version["version"], version["stage"])
    print(response.content)


def data(result: str) -> dict:
    """Studio tools return JSON with either data or an error code."""
    response = json.loads(result)
    if not response["ok"]:
        raise RuntimeError(response["error"]["code"])
    return response["data"]


def compose_workflow(studio: StudioTools) -> None:
    """Compose a loop, then see how expected_version protects two editors."""
    suffix = uuid4().hex[:8]
    checker = data(
        studio.create_agent(
            name=f"Draft Checker {suffix}",
            instructions="Check one arithmetic claim and answer true or false.",
            tool_names=["calculator"],
            publish=True,
        )
    )
    review = {"name": "recheck", "agent_id": checker["id"]}
    workflow = data(
        studio.create_workflow(
            name=f"Claim Review {suffix}",
            steps=[
                {"name": "first-pass", "agent_id": checker["id"]},
                {
                    "type": "loop",
                    "name": "review",
                    "max_iterations": 2,
                    "steps": [review],
                },
            ],
            publish=True,
        )
    )
    workflow_id = workflow["id"]
    validation = data(studio.validate_component(workflow_id))
    print("Workflow:", workflow_id, "Steps:", workflow["steps"])
    print("Valid:", validation["valid"])

    # Both editors read the same version. The second must refresh before saving.
    version = workflow["version"]
    edited = data(
        studio.edit_workflow(
            workflow_id,
            description="Check a claim, then review it up to two more times.",
            expected_version=version,
        )
    )
    print("New draft:", edited["draft_version"])
    stale = json.loads(
        studio.edit_workflow(
            workflow_id,
            description="An edit from an older view.",
            expected_version=version,
        )
    )
    if stale["ok"]:
        print("Second edit saved:", stale["data"]["draft_version"])
    else:
        error = stale["error"]
        if error["code"] != "version_conflict":
            raise RuntimeError(error["code"])
        print("Second edit declined:", error["code"], "Retryable:", error["retryable"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workflow-only", action="store_true", help="Skip the paid Claude example."
    )
    args = parser.parse_args()
    db = SqliteDb(
        id="standalone-studio-db", db_file=str(DB_DIR / "standalone_studio.db")
    )
    registry = Registry(
        name="Standalone Studio Registry",
        tools=[CalculatorTools()],
        models=[OpenAIResponses(id="gpt-6.1-terra"), Claude(id="claude-sonnet-4-6")],
        dbs=[db],
    )
    studio = StudioTools(
        registry=registry,
        db=db,
        default_model_id="gpt-6.1-terra",
        # Limit what the model can call. Direct Python still has the full toolkit.
        include_tools=[
            "list_tools",
            "list_models",
            "create_agent",
            "validate_component",
            "run_agent",
            "publish_component",
            "edit_agent",
            "list_versions",
        ],
    )
    if not args.workflow_only:
        publish_tutor(studio, db)
    compose_workflow(studio)
