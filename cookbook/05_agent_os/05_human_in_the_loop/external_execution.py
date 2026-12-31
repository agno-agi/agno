"""Simulate mail delivery in a client and return its receipt to a paused team.

Set OPENAI_API_KEY on the server. Run this file, then run it with --demo
in a second terminal. The example uses only sample data.
"""

import argparse
import json

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.run.requirement import RunRequirement
from agno.team import Team
from agno.tools import tool
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
TEAM_ID = "communications-team"
RUNS = f"/teams/{TEAM_ID}/runs"


@tool(external_execution=True)
def send_email(to: str, subject: str, body: str) -> str:
    """Ask the client to deliver an email."""
    return ""


def app() -> FastAPI:
    db = SqliteDb(
        id="external-execution-db", db_file="tmp/agent_os_hitl_external_execution.db"
    )
    writer = Agent(
        id="email-agent",
        name="Email Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[send_email],
        instructions="""\
Call send_email with the requested recipient, subject and body.
Wait for the client receipt before reporting the outcome.""",
    )
    team = Team(
        id=TEAM_ID,
        name="Communications Team",
        model="openai:gpt-6.1-terra",
        db=db,
        members=[writer],
        instructions="Delegate the message to the Email Agent and report its receipt.",
        store_member_responses=True,
    )
    return AgentOS(
        id="external-execution-os", db=db, agents=[writer], teams=[team]
    ).get_app()


def run_demo() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        response = client.post(
            RUNS,
            data={
                "message": (
                    "Email ops@example.com with subject 'Maintenance' and body "
                    "'The maintenance window starts at 18:00 UTC.'"
                ),
                "stream": "false",
            },
        )
        response.raise_for_status()
        run = response.json()
        print("Initial status:", run["status"])
        if run["status"] == "COMPLETED":
            print("Answered without a pause:", run.get("content"))
            return
        if run["status"] != "PAUSED":
            raise RuntimeError(
                f"Run stopped with {run['status']}: {run.get('content')}"
            )
        pending = run.get("requirements") or []
        if len(pending) != 1:
            raise ValueError("The client handles one email at a time.")
        request = RunRequirement.from_dict(pending[0])
        tool_call = request.tool_execution
        if (
            not tool_call
            or tool_call.tool_name != "send_email"
            or not request.needs_external_execution
        ):
            raise ValueError("Only a client-side email request can be simulated.")

        # No email leaves this process.
        print("Email preview:", tool_call.tool_args)
        request.set_external_execution_result("Simulated delivery. Receipt demo-001.")
        response = client.post(
            f"{RUNS}/{run['run_id']}/continue",
            data={
                "requirements": json.dumps([request.to_dict()]),
                "session_id": run["session_id"],
                "stream": "false",
            },
        )
        response.raise_for_status()
        run = response.json()
        if run["status"] != "COMPLETED":
            raise RuntimeError(
                f"Run stopped with {run['status']}: {run.get('content')}"
            )
        print(run["status"], run.get("content"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Call the running server.")
    args = parser.parse_args()
    if args.demo:
        run_demo()
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
