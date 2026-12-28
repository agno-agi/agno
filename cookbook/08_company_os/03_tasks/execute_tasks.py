"""Serve a release-note workflow that runs accepted tasks on a durable queue."""

import json
from os import getenv

import uvicorn
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.goals import GoalsConfig
from agno.os import AgentOS, QueueConfig
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI


def draft_release_note(step_input: StepInput) -> StepOutput:
    """Format the task brief and the references supplied by the reviewer."""
    task = json.loads(step_input.input)
    lines = ["## Installation", task["brief"] or "Add the reviewed change here."]
    for item in task["evidence"]:
        if item.get("reference"):
            lines.append(f"- {item['reference']}")
    return StepOutput(content="\n\n".join(lines))


def app(port: int = 7777) -> FastAPI:
    queue_db = PostgresDb(
        db_url=getenv(
            "COMPANY_QUEUE_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        ),
        db_schema="company_release_demo",
    )
    # Keep the durable queue in PostgreSQL even when trying SQLite for local records.
    db = (
        SqliteDb(db_file="tmp/company_release_demo.db")
        if getenv("COMPANY_DB") == "sqlite"
        else queue_db
    )

    writer = Workflow(
        id="draft",
        name="Draft release notes",
        db=db,
        steps=[Step(name="Draft", executor=draft_release_note)],
    )

    agent_os = AgentOS(
        telemetry=False,
        db=db,
        workflows=[writer],
        goals=GoalsConfig(cron="* * * * *"),
        queue=QueueConfig(durable=True, db=queue_db),
        scheduler=getenv("COMPANY_AUTOMATION") == "1",
        scheduler_base_url=f"http://127.0.0.1:{port}",
    )
    return agent_os.get_app()


if __name__ == "__main__":
    port = int(getenv("AGENT_OS_PORT", "7777"))
    uvicorn.run(app(port=port), host="127.0.0.1", port=port)
