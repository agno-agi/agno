"""Choose tools, supply instructions and approve a Studio draft through AgentOS.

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
TOOL_NAMES = ["calculator", "reasoning_tools"]
AUTO_INSTRUCTIONS = "Check arithmetic with the calculator and explain each step."

DEMO_USER_ID = "agentos-hitl-user"

DB_DIR = Path(__file__).parent / "tmp"

db = SqliteDb(
    id="studio-hitl-agentos-db",
    db_url=f"sqlite:///{DB_DIR}/studio_hitl_agentos.db",
)

registry = Registry(
    name="AgentOS HITL Studio Registry",
    tools=[CalculatorTools(), ReasoningTools()],
    models=[OpenAIResponses(id="gpt-6.1-terra")],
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
            include_tools=["list_models", "list_tools", "create_agent"],
            # Keep confirmation on destructive operations if you expand include_tools.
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
Help the user design one draft agent. Discover the tools and models first.
Use ask_user for one multi-select question with exactly calculator and reasoning_tools.
Use get_user_input for one field named instructions with field_type str.
Wait for both answers before calling create_agent. Copy the chosen tool names
and instructions verbatim. Use gpt-6.1-terra, the requested name and ID,
and publish=false. Do not supply other settings. If declined, stop.
""",
    db=db,
    tool_call_limit=12,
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
    telemetry=False,
)
app = agent_os.get_app()


def matches_draft(
    args: dict, component_id: str, tools: list[str], instructions: str
) -> bool:
    """Approve only the requested settings. Never publish from this example."""
    return (
        args.get("name") == component_id
        and args.get("component_id", component_id) == component_id
        and args.get("publish", False) is False
        and args.get("model_id", "gpt-6.1-terra") == "gpt-6.1-terra"
        and args.get("tool_names") == tools
        and args.get("instructions") == instructions
        and args.keys()
        <= {"name", "component_id", "publish", "model_id", "tool_names", "instructions"}
    )


def answer_requests(
    tools: list[dict[str, Any]], component_id: str, answered: set[str]
) -> None:
    """Change only the pending fields before returning the tools to AgentOS."""
    pending = False
    for tool in tools:
        name = tool.get("tool_name")
        if tool.get("requires_confirmation") and tool.get("confirmed") is None:
            if (
                name != "create_agent"
                or answered != {"ask_user", "get_user_input"}
                or not matches_draft(
                    tool.get("tool_args") or {},
                    component_id,
                    ["calculator"],
                    AUTO_INSTRUCTIONS,
                )
            ):
                raise RuntimeError(
                    "The proposal differs from the requested draft. No approval sent."
                )
            print("Approving draft:", component_id)
            tool["confirmed"] = True
        elif tool.get("requires_user_input") and tool.get("answered") is not True:
            if "create_agent" in answered:
                raise RuntimeError("The draft decision has already been made.")
            if name == "ask_user":
                questions = tool.get("user_feedback_schema") or []
                if len(questions) != 1 or not questions[0].get("multi_select"):
                    raise ValueError("Expected one multi-select question about tools.")
                options = questions[0].get("options") or []
                if sorted(option["label"] for option in options) != TOOL_NAMES:
                    raise ValueError(
                        "Only calculator and reasoning_tools are supported."
                    )
                questions[0]["selected_options"] = ["calculator"]
                for option in options:
                    option["selected"] = option["label"] == "calculator"
                print("Selected calculator")
            elif name == "get_user_input":
                fields = tool.get("user_input_schema") or []
                if (
                    len(fields) != 1
                    or fields[0].get("name") != "instructions"
                    or fields[0].get("field_type") != "str"
                    or fields[0].get("value") is not None
                ):
                    raise ValueError(
                        "Only a single text field named instructions is supported."
                    )
                fields[0]["value"] = AUTO_INSTRUCTIONS
                print("Instructions:", AUTO_INSTRUCTIONS)
            else:
                raise ValueError("Unexpected input request.")
            tool["answered"] = True
        else:
            continue
        answered.add(name)
        pending = True
    if not pending:
        raise RuntimeError("No pending request to answer.")


def run_demo() -> None:
    """Approve a single calculator draft on the local server."""
    component_id = f"os-math-guide-{uuid4().hex[:8]}"
    session_id = f"studio-hitl-{component_id}"
    with httpx.Client(base_url=BASE_URL, timeout=180.0, trust_env=False) as client:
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
        run_id = run["run_id"]
        answered: set[str] = set()
        for _ in range(6):
            if run["status"] != "PAUSED":
                break
            if run.get("session_id") != session_id or run.get("run_id") != run_id:
                raise RuntimeError("Refusing to continue a different run or session.")
            tools = run.get("tools") or []
            answer_requests(tools, component_id, answered)
            response = client.post(
                f"/agents/{AGENT_ID}/runs/{run_id}/continue",
                data={
                    "tools": json.dumps(tools),
                    "session_id": session_id,
                    "user_id": DEMO_USER_ID,
                    "stream": "false",
                },
            )
            response.raise_for_status()
            run = response.json()

        if run["status"] == "PAUSED":
            raise RuntimeError("Stopped after six continuations.")
        if run["status"] != "COMPLETED" or "create_agent" not in answered:
            raise RuntimeError(
                f"Run {run_id} ended with {run['status']} without completing the review."
            )
        response = client.get(f"/components/{component_id}")
        response.raise_for_status()
        component = response.json()
        if (
            component.get("component_id") != component_id
            or component.get("user_id") != DEMO_USER_ID
            or component.get("current_version") is not None
        ):
            raise RuntimeError(
                "Could not verify an unpublished draft for the requesting user."
            )

    print("Saved draft:", component_id, "Owner:", component["user_id"])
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
