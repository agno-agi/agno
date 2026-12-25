"""Offer public support chat and MCP while reserving a workflow for JWT callers."""

import argparse
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS, MCPConfig
from agno.os.public import PublicSurface
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI
from pydantic import BaseModel


def service_description() -> str:
    """Describe the support service."""
    return "Ask the support agent for help with Agno."


class Page(BaseModel):
    path: str
    title: str | None = None


class Deployment(BaseModel):
    pages: list[Page]


def check_docs(step_input: StepInput) -> StepOutput:
    """Check that every page in a deployment has a title."""
    pages = Deployment.model_validate(step_input.input).pages
    return StepOutput(
        content={"missing_titles": [page.path for page in pages if not page.title]}
    )


def app() -> FastAPI:
    db_url = getenv("PAGE_DEMO_DB_URL")
    if not db_url:
        raise SystemExit("Set PAGE_DEMO_DB_URL to a dedicated PostgreSQL database.")
    db = PostgresDb(db_url=db_url)
    if not (getenv("JWT_VERIFICATION_KEY") or getenv("JWT_JWKS_FILE")):
        raise SystemExit(
            "Set JWT_VERIFICATION_KEY or JWT_JWKS_FILE to verify Control Plane access."
        )
    agent = Agent(id="support", name="Support", model="openai:gpt-6.1-terra", db=db)
    # Only callers with workflow permissions can run this deployment check.
    check = Workflow(
        id="check-docs",
        name="Check docs",
        input_schema=Deployment,
        db=db,
        steps=[Step(name="check", executor=check_docs)],
    )
    agent_os = AgentOS(
        telemetry=False,
        id="public-support",
        agents=[agent],
        workflows=[check],
        db=db,
        authorization=True,
        public=PublicSurface(agents=[agent], mcp=True),
        mcp=MCPConfig(tools=[service_description], default_tools=False, stateless=True),
        cors_allowed_origins=["https://os.agno.com", "http://localhost:3000"],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Build the app without starting the server.",
    )
    args = parser.parse_args()
    application = app()
    if args.check:
        print(
            "Public chat and MCP configured. The deployment workflow requires JWT permissions."
        )
    else:
        uvicorn.run(application, host="127.0.0.1", port=7777)
