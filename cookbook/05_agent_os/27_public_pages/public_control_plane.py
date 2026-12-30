"""Serve anonymous chat and MCP alongside a JWT-authenticated Control Plane.

Set PAGE_DEMO_DB_URL and JWT_VERIFICATION_KEY (the Control Plane's RS256 public
key), then run this file. Add --check to validate configuration without starting
PostgreSQL or making a model call. OPENAI_API_KEY is needed for live chat.
"""

import argparse
from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, MCPConfig
from agno.os.public import PublicSurface
from agno.workflow import Step, StepInput, StepOutput, Workflow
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
    pages = step_input.input.pages
    return StepOutput(
        content={"missing_titles": [page.path for page in pages if not page.title]}
    )


db = PostgresDb(
    db_url=getenv(
        "PAGE_DEMO_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/page_demo"
    )
)
agent = Agent(
    id="support", name="Support", model=OpenAIResponses(id="gpt-5.6-luna"), db=db
)
# Only callers with workflow permissions can run this deployment check.
check = Workflow(
    id="check-docs",
    name="Check docs",
    input_schema=Deployment,
    db=db,
    steps=[Step(name="check", executor=check_docs)],
)
agent_os = AgentOS(
    id="public-support",
    agents=[agent],
    workflows=[check],
    db=db,
    authorization=True,
    public=PublicSurface(agents=[agent], mcp=True),
    mcp=MCPConfig(tools=[service_description], stateless=True),
    cors_allowed_origins=["https://os.agno.com", "http://localhost:3000"],
)
app = agent_os.get_app()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Validate configuration without serving"
    )
    args = parser.parse_args()
    if args.check:
        print("Public chat, explicit MCP tools and JWT API access are configured.")
    else:
        agent_os.serve(app=app)
