"""Start a prepared investigation from Slack and follow the result in its thread."""

import argparse
import asyncio
import os

from agno.company.manager import CompanyManager
from agno.db.postgres import PostgresDb
from agno.job_queue import QueueConfig
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.os.interfaces.slack import Slack
from agno.registry import Registry
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI


async def investigate(step_input: StepInput) -> StepOutput:
    """Simulate a slow investigation so the caller can ask for progress."""
    await asyncio.sleep(int(os.getenv("TASK_SECONDS", "60")))
    return StepOutput(
        content="The nightly export failed because the job still uses the old IAM role."
    )


def build_investigator() -> tuple[PostgresDb, Workflow]:
    db = PostgresDb(
        id="slack-super-agent-db",
        db_url=os.environ["COMPANY_DB_URL"],
        db_schema="slack_super_agent",
    )
    workflow = Workflow(
        id="investigator",
        name="Investigator",
        description="Investigate a sample billing export failure.",
        db=db,
        steps=[Step(name="investigate", executor=investigate)],
    )
    return db, workflow


def prepare_task() -> None:
    db, investigator = build_investigator()
    company = CompanyManager(db=db, registry=Registry(workflows=[investigator]))
    task = company.create_task(
        title="Investigate the nightly export failure",
        brief="Find why the nightly billing export to S3 fails with access denied.",
        status="ready",
        executor_type="workflow",
        executor_id="investigator",
        start_on_request=True,
    )
    print(f"Ask Super Agent in Slack: Start Task {task['id']}")


def app() -> FastAPI:
    operator = os.environ["SLACK_OPERATOR_ID"].strip()
    if not operator:
        raise ValueError("Set SLACK_OPERATOR_ID to your Slack member ID.")
    db, investigator = build_investigator()
    model = OpenAIResponses(id="gpt-6.1-terra")
    agent_os = AgentOS(
        id="slack-super-agent-os",
        db=db,
        registry=Registry(workflows=[investigator]),
        workflows=[investigator],
        company=CompanyConfig(model=model),
        manager=OSManager(model=model, access_docs=False),
        queue=QueueConfig(durable=True, db=db),
        telemetry=False,
    )
    agent_os.interfaces.append(
        Slack(team=agent_os.manager, users={operator: "operator"})
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepare", action="store_true", help="Create one ready Task and exit."
    )
    if parser.parse_args().prepare:
        prepare_task()
    else:
        import uvicorn

        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
