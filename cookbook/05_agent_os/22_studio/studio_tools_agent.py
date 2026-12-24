"""Create and publish an agent from the registry over HTTP.

Run this file with --demo in another terminal. Look for the new component's
owner and published version.
"""

import argparse
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.registry import Registry
from agno.tools.calculator import CalculatorTools
from agno.tools.studio import StudioTools
from fastapi import FastAPI

PORT = int(os.getenv("PORT", "7777"))
BASE_URL = os.getenv("AGENT_OS_BASE_URL", f"http://127.0.0.1:{PORT}")
STUDIO_AGENT_ID = "studio-agent"

DB_DIR = Path(__file__).parent / "tmp"

db = SqliteDb(
    id="studio-tools-db",
    db_url=f"sqlite:///{DB_DIR}/studio_tools.db",
)

registry = Registry(
    name="Studio Registry",
    tools=[CalculatorTools()],
    models=[
        OpenAIResponses(id="gpt-6.1-terra"),
        Claude(id="claude-sonnet-4-6"),
    ],
    dbs=[db],
)

greeter = Agent(
    id="greeter",
    name="Greeter",
    model="openai:gpt-6.1-terra",
    instructions="Welcome the user in one sentence.",
    db=db,
)

reporter = Agent(
    id="reporter",
    name="Reporter",
    model="openai:gpt-6.1-terra",
    instructions="Summarize supplied facts in two sentences.",
    db=db,
)

# Versioning is on by default: this construction carries the full lifecycle
# (drafts, validate, publish, rollback). Passing include_agents makes the two
# code-defined Agents available as Team members and Workflow steps.
studio_tools = StudioTools(
    registry=registry,
    db=db,
    include_agents=[greeter, reporter],
    default_model_id="gpt-6.1-terra",
)

studio_agent = Agent(
    id=STUDIO_AGENT_ID,
    name="Studio Agent",
    model="openai:gpt-6.1-terra",
    tools=[studio_tools],
    instructions="""\
Use StudioTools to compose persisted components from registry primitives.
Discover exact model and tool names before creating a component.
Creates are drafts unless the user asks you to publish.
Report the component id, version, stage, and next lifecycle action.
""",
    db=db,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create local storage before AgentOS initializes the tables."""
    DB_DIR.mkdir(exist_ok=True)
    yield


agent_os = AgentOS(
    lifespan=lifespan,
    id="studio-tools-os",
    name="Studio Tools AgentOS",
    description="AgentOS with code-defined and Studio-created components.",
    agents=[greeter, reporter, studio_agent],
    registry=registry,
    db=db,
)
app = agent_os.get_app()


def run_demo() -> None:
    """Use the live Studio Agent to create and publish one persisted Agent."""
    component_id = f"api-math-guide-{uuid4().hex[:8]}"
    with httpx.Client(base_url=BASE_URL, timeout=180.0) as client:
        registry_response = client.get("/registry", params={"limit": 100})
        registry_response.raise_for_status()
        registry_names = {item["name"] for item in registry_response.json()["data"]}
        if "calculator" not in registry_names or "gpt-6.1-terra" not in registry_names:
            raise RuntimeError("Registry discovery omitted the expected model or tool")

        response = client.post(
            f"/agents/{STUDIO_AGENT_ID}/runs",
            data={
                "message": (
                    "Call list_models and list_tools, then create an agent named "
                    f"'{component_id}' with model 'gpt-6.1-terra', exact tool name "
                    "'calculator', and instructions 'Explain arithmetic clearly.' "
                    "Pass publish=true so it is live immediately. "
                    "Do not edit or run it."
                ),
                "session_id": f"studio-tools-{component_id}",
                # The framework injects this caller's RunContext into every
                # StudioTools call: the created component is OWNED by this
                # user. It publishes on create, so other users can read and
                # run it, but only this user can edit or archive it; while a
                # component is draft-only, other users get component_not_found.
                "user_id": "studio-demo-user",
                "stream": "false",
            },
        )
        response.raise_for_status()
        run = response.json()
        if run["status"] != "COMPLETED":
            raise RuntimeError(f"Expected COMPLETED, got {run['status']}")

        component_response = client.get(f"/components/{component_id}")
        component_response.raise_for_status()
        component = component_response.json()
        if component.get("user_id") != "studio-demo-user":
            raise RuntimeError("Expected the caller to own the published agent")
        if component.get("current_version") != 1:
            raise RuntimeError(f"Expected published version 1, got {component}")

    print(f"Run: {run['run_id']} -> {run['status']}")
    print(f"Component: {component['component_id']} v{component['current_version']}")
    print(f"Owner: {component.get('user_id')}")
    print(run.get("content"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run the HTTP client against a server already listening on port 7777.",
    )
    args = parser.parse_args()

    if args.demo:
        run_demo()
    else:
        agent_os.serve(app=app, host="127.0.0.1", port=PORT)
