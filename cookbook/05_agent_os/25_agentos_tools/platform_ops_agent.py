"""Trace two worker runs and ask an operations agent to summarize the activity.

AgentOSTools reads the same SQLite database that records the worker's runs.
"""

import json
from argparse import ArgumentParser
from functools import cache
from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.run.base import RunStatus
from agno.tools.agentos import AgentOSTools
from agno.tools.calculator import CalculatorTools
from fastapi import FastAPI
from starlette.types import Receive, Scope, Send

DB_DIR = Path(__file__).parent / "tmp"

db = SqliteDb(id="platform-ops-db", db_url=f"sqlite:///{DB_DIR}/platform_ops.db")

worker = Agent(
    id="research-worker",
    name="Research Worker",
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
    instructions="Answer briefly. Use the calculator for any arithmetic.",
    db=db,
)

ops_agent = Agent(
    id="platform-ops",
    name="Platform Ops",
    model="openai:gpt-6.1-terra",
    tools=[AgentOSTools(db=db)],
    instructions="""\
You answer operations questions about this AgentOS deployment.
Ground every number in a tool result and mention the time window.
""",
    db=db,
)


def build_agent_os() -> AgentOS:
    DB_DIR.mkdir(exist_ok=True)
    return AgentOS(
        id="platform-ops-os",
        name="Platform Ops AgentOS",
        description="AgentOS with a worker agent and a read-only platform ops agent.",
        agents=[worker, ops_agent],
        db=db,
        tracing=True,
    )


@cache
def create_app() -> FastAPI:
    return build_agent_os().get_app()


async def app(scope: Scope, receive: Receive, send: Send) -> None:
    """Build the server once, when the ASGI server starts."""
    await create_app()(scope, receive, send)


def run_demo() -> None:
    # Enable tracing for the worker without starting a server.
    build_agent_os()
    session_id = str(uuid4())
    for question in ("What is 41 * 73?", "What is 12 + 30?"):
        result = worker.run(question, session_id=session_id, user_id="demo-user")
        if result.status != RunStatus.completed:
            raise RuntimeError(
                f"Worker run {result.run_id} ended with {result.status.value}"
            )

    show_activity()

    # Now let the ops agent answer from the same data
    ops_agent.print_response(
        "Summarize activity on this platform: how many runs, by which agents, "
        "which tools were used, and how many tokens were spent."
    )


def show_activity() -> None:
    """Read aggregate activity from the local database without running an agent."""
    toolkit = AgentOSTools(db=db)
    activity = json.loads(toolkit.get_run_activity(days=1))
    tools = json.loads(toolkit.get_tool_activity(days=1))
    metrics = json.loads(toolkit.get_platform_metrics(days=1))
    for result in (activity, tools, metrics):
        if "error" in result:
            raise RuntimeError(result["error"])

    for row in activity["agents"]:
        print(
            row["agent_id"],
            "traces:",
            row["total_traces"],
            "average ms:",
            row["avg_duration_ms"],
        )
    print("Tools used:", [row["name"] for row in tools["tools_most_used"]])
    print("Sessions today:", metrics["totals"]["agent_sessions"])
    print("Tokens today:", metrics["totals"]["total_tokens"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        action="store_true",
        help="Read existing activity without making model calls.",
    )
    if parser.parse_args().report:
        if not (DB_DIR / "platform_ops.db").is_file():
            raise SystemExit(
                "No local activity yet. Run the demo first to record worker traces."
            )
        show_activity()
    else:
        run_demo()
