"""Start a billing investigation in chat and review a suggested fix."""

import asyncio
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.goals import Goal, GoalsConfig
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager, QueueConfig
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI


def read_export_logs() -> str:
    """Read the last export from a fictional billing system."""
    return (
        "02:00 billing-export-old attempted PutObject on billing-exports. AccessDenied."
    )


def list_iam_roles() -> str:
    """List the sample export roles and their permissions."""
    return "billing-export-new can write to billing-exports. billing-export-old lost its policy."


def preview_export_role(role: str) -> str:
    """Simulate the next export with the chosen role. No configuration changes."""
    result = "200 OK" if role == "billing-export-new" else "AccessDenied"
    return f"Dry run with {role} returned {result}."


async def check_export(step_input: StepInput) -> StepOutput:
    # Leave the chat responsive while the workflow waits.
    await asyncio.sleep(int(getenv("TASK_SECONDS", "60")))
    return StepOutput(content=read_export_logs())


def app() -> FastAPI:
    db = PostgresDb(
        db_url=getenv("COMPANY_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
        db_schema="company_export_chat",
    )
    log_check = Workflow(
        id="log-check",
        name="Export log check",
        db=db,
        steps=[Step(name="Read export logs", executor=check_export)],
    )
    investigator = Agent(
        id="investigator",
        name="Investigator",
        db=db,
        model="openai:gpt-6.1-terra",
        tools=[read_export_logs, list_iam_roles, preview_export_role],
        instructions="""\
Check the log and the available roles. Explain what failed and why.
On the first attempt, recommend a role and ask which role to try.
When the task includes review_feedback, use the requested role in a dry run.
Report which checks you ran. All changes are simulated.
""",
    )

    model = OpenAIResponses(id="gpt-6.1-terra")
    agent_os = AgentOS(
        telemetry=False,
        id="export-chat",
        db=db,
        workflows=[log_check],
        agents=[investigator],
        goals=GoalsConfig(model=model, goals=[Goal(id="billing", name="Billing")]),
        manager=OSManager(model=model, access_docs=False),
        queue=QueueConfig(durable=True, db=db),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    port = int(getenv("AGENT_OS_PORT", "7777"))
    uvicorn.run(app(), host="127.0.0.1", port=port)
