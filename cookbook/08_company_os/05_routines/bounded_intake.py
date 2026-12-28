"""Turn a release note into one automatically accepted review task."""

import json
from os import getenv
from pathlib import Path
from time import time

import uvicorn
from agno.company import CompanyManager
from agno.db.postgres import PostgresDb
from agno.goals import Goal, GoalsConfig, Routine, Source
from agno.os import AgentOS, QueueConfig
from agno.run.base import RunContext
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI


def prepare_change(step_input: StepInput) -> StepOutput:
    task = json.loads(step_input.input)
    return StepOutput(content="Proposed edit: " + task["brief"])


def app(port: int = 7777) -> FastAPI:
    db = PostgresDb(
        db_url=getenv(
            "COMPANY_QUEUE_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        ),
        db_schema="company_intake_demo",
    )
    manager = CompanyManager(db)

    def review_release(step_input: StepInput, run_context: RunContext) -> StepOutput:
        """Propose an update when the release notes require Python 3.11."""
        note = manager.read_source("release-notes", run_context.run_id)[0]
        if "Python 3.11" not in note["content"]:
            return StepOutput(content="No Python 3.11 change in this release.")

        project = manager.create_project(goal_id="docs", name="Update the guide")
        task = manager.intake(
            source_id="release-notes",
            run_id=run_context.run_id,
            project_id=project["id"],
            proposal={
                "title": "Update the minimum Python version",
                "brief": "Replace Python 3.9 with Python 3.11 in the guide.",
                "proposal_key": "python-minimum",
                "evidence_links": [note["link"]],
                "evidence_hashes": {note["link"]: note["content_hash"]},
            },
        )
        return StepOutput(content=task["title"])

    reviewer = Workflow(
        id="review", db=db, steps=[Step(name="Scan", executor=review_release)]
    )
    editor = Workflow(
        id="edit", db=db, steps=[Step(name="Draft", executor=prepare_change)]
    )

    intake = Routine(
        name="review-release",
        instructions="Read the release notes and propose a Python version update.",
        executor_type="workflow",
        executor_id="review",
        auto_accept={
            "default_executor": "edit",
            "executors": ["edit"],
            "source_ids": ["release-notes"],
            "required_checks": ["has_source_evidence", "executor_registered"],
            "limits": {"max_acceptances": 1, "expires_at": int(time()) + 3600},
        },
    )
    notes = Path(__file__).with_name("release_notes.md").resolve()
    docs = Goal(
        id="docs",
        name="Documentation",
        sources=[Source(id="release-notes", type="markdown", reference=str(notes))],
        routines=[intake],
    )

    agent_os = AgentOS(
        telemetry=False,
        db=db,
        workflows=[reviewer, editor],
        goals=GoalsConfig(goals=[docs], cron="* * * * *"),
        queue=QueueConfig(durable=True),
        scheduler=True,
        scheduler_base_url=f"http://127.0.0.1:{port}",
    )
    return agent_os.get_app()


if __name__ == "__main__":
    port = int(getenv("AGENT_OS_PORT", "7777"))
    uvicorn.run(app(port=port), host="127.0.0.1", port=port)
