"""Resolve three Studio pauses through the AgentOS continuation endpoint.

Run this file with --demo in another terminal to select a tool, supply
instructions and approve the requested draft.
"""

import argparse
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.anthropic import Claude
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.registry import Registry
from agno.tools.calculator import CalculatorTools
from agno.tools.reasoning import ReasoningTools
from agno.tools.studio import StudioTools
from agno.tools.user_control_flow import UserControlFlowTools
from agno.tools.user_feedback import UserFeedbackTools
from fastapi import FastAPI

PORT = int(os.getenv("PORT", "7777"))
BASE_URL = os.getenv("AGENT_OS_BASE_URL", f"http://127.0.0.1:{PORT}")
AGENT_ID = "studio-hitl-agent"
AUTO_INSTRUCTIONS = "Explain reliable research methods in concise steps."

# Components created during a run are OWNED by the run's user: only that user
# can edit or archive them. Drafts answer component_not_found to other scoped
# users; published components are readable and runnable platform-wide.
DEMO_USER_ID = "agentos-hitl-user"

DB_DIR = Path(__file__).parent / "tmp"

db = SqliteDb(
    id="studio-hitl-agentos-db",
    db_url=f"sqlite:///{DB_DIR}/studio_hitl_agentos.db",
)

registry = Registry(
    name="AgentOS HITL Studio Registry",
    tools=[CalculatorTools(), ReasoningTools()],
    models=[
        OpenAIResponses(id="gpt-6.1-terra"),
        Claude(id="claude-sonnet-4-6"),
    ],
    dbs=[db],
)

studio_agent = Agent(
    id=AGENT_ID,
    name="AgentOS HITL Studio Agent",
    model="openai:gpt-6.1-terra",
    tools=[
        StudioTools(
            registry=registry,
            db=db,
            default_model_id="gpt-6.1-terra",
            # This list replaces the defaults. Keep the deletion safeguards.
            requires_confirmation_tools=[
                "create_agent",
                "archive_component",
                "delete_version",
            ],
            create_teams=False,
            create_workflows=False,
        ),
        UserFeedbackTools(),
        UserControlFlowTools(),
    ],
    instructions="""\
Help the user compose one Agent from registry primitives.
Call list_tools and list_models first.
Ask which tools to use with one multi-select ask_user question.
Offer the buildable tools using the exact names from list_tools.
Request instructions with one string field in get_user_input.
Do not combine the missing tool and instruction questions in chat.
After both answers, call create_agent with the requested name and ID.
Leave the new agent as a draft: do not validate, publish, or run it.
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
    id="studio-hitl-os",
    name="Studio HITL AgentOS",
    description="Studio composition with API-visible human-in-the-loop pauses.",
    agents=[studio_agent],
    registry=registry,
    db=db,
)
app = agent_os.get_app()


def resolve_paused_tools(tools: list[dict[str, Any]], component_id: str) -> list[str]:
    """Resolve every active feedback, input, or confirmation tool payload."""
    observed: list[str] = []
    for tool in tools:
        feedback_schema = tool.get("user_feedback_schema") or []
        if feedback_schema and tool.get("answered") is not True:
            for question in feedback_schema:
                options = question.get("options") or []
                labels = [option["label"] for option in options]
                selected = ["calculator"] if "calculator" in labels else labels[:1]
                question["selected_options"] = selected
                for option in options:
                    option["selected"] = option["label"] in selected
            tool["answered"] = True
            observed.append("user_feedback")
            continue

        input_schema = tool.get("user_input_schema") or []
        if input_schema and tool.get("answered") is not True:
            for field in input_schema:
                if field.get("value") is None:
                    field["value"] = AUTO_INSTRUCTIONS
            tool["answered"] = True
            observed.append("user_input")
            continue

        if tool.get("requires_confirmation") and tool.get("confirmed") is None:
            args = tool.get("tool_args") or {}
            if (
                tool.get("tool_name") != "create_agent"
                or (args.get("component_id") or args.get("name")) != component_id
                or args.get("publish")
            ):
                raise RuntimeError(
                    "Automatic approval is limited to the requested draft"
                )
            tool["confirmed"] = True
            observed.append("confirmation")

    if not observed:
        raise RuntimeError("Paused response did not contain a resolvable tool")
    return observed


def run_demo() -> None:
    """Resolve all three pause types through the AgentOS continuation endpoint."""
    component_id = f"os-research-buddy-{uuid4().hex[:8]}"
    session_id = f"studio-hitl-{component_id}"
    with httpx.Client(base_url=BASE_URL, timeout=180.0) as client:
        response = client.post(
            f"/agents/{AGENT_ID}/runs",
            data={
                "message": f"Create an agent with name and ID '{component_id}'.",
                "session_id": session_id,
                "user_id": DEMO_USER_ID,
                "stream": "false",
            },
        )
        response.raise_for_status()
        run = response.json()
        observed: list[str] = []
        rounds = 0

        while run["status"] == "PAUSED":
            tools = run.get("tools") or []
            observed.extend(resolve_paused_tools(tools, component_id))
            response = client.post(
                f"/agents/{AGENT_ID}/runs/{run['run_id']}/continue",
                data={
                    "tools": json.dumps(tools),
                    "session_id": run["session_id"],
                    "user_id": DEMO_USER_ID,
                    "stream": "false",
                },
            )
            response.raise_for_status()
            run = response.json()
            rounds += 1
            if rounds > 6:
                raise RuntimeError(
                    "Studio Agent did not finish after six continuation rounds"
                )

        if run["status"] != "COMPLETED":
            raise RuntimeError(f"Expected COMPLETED, got {run['status']}")
        expected = ["user_feedback", "user_input", "confirmation"]
        if observed != expected:
            raise RuntimeError(
                f"Expected pause sequence {expected}, observed {observed}"
            )

        component_response = client.get(f"/components/{component_id}")
        component_response.raise_for_status()
        component = component_response.json()
        # The confirmed create wrote a DRAFT: current_version stays unset until
        # publish_component promotes version 1, and POST /agents/{id}/runs for
        # this component answers 404 until then.
        if component.get("user_id") != DEMO_USER_ID:
            raise RuntimeError("Expected the caller to own the draft")
        if component.get("current_version") is not None:
            raise RuntimeError(f"Expected a draft-only component, got {component}")

    print(f"Pause sequence: {observed}")
    print(f"Final run: {run['run_id']} -> {run['status']}")
    print(f"Created component: {component['component_id']} (draft, unpublished)")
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
