"""Review a simulated billing restart before continuing the agent run.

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
from agno.tools import tool
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
AGENT_ID = "confirmation-agent"
RUNS = f"/agents/{AGENT_ID}/runs"


@tool(requires_confirmation=True)
def restart_service(service: str) -> str:
    """Simulate a service restart."""
    return f"Simulated restart of {service}."


def app() -> FastAPI:
    db = SqliteDb(id="confirmation-db", db_file="tmp/agent_os_hitl_basic.db")
    agent = Agent(
        id=AGENT_ID,
        name="Confirmation Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[restart_service],
        instructions="""\
Call restart_service with the requested service name. The tool handles confirmation.
Report whether the simulation ran or was declined.""",
    )
    return AgentOS(id="confirmation-os", db=db, agents=[agent]).get_app()


def run_demo(approve: bool) -> None:
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        response = client.post(
            RUNS,
            data={
                "message": "Restart the billing service.",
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

        tools = run.get("tools") or []
        if len(tools) != 1 or not tools[0].get("requires_confirmation"):
            raise ValueError("Only one confirmation can be reviewed at a time.")
        request = tools[0]
        if request["tool_name"] != "restart_service" or request["tool_args"] != {
            "service": "billing"
        }:
            raise ValueError("Only the simulated billing restart can be reviewed.")
        request["confirmed"] = approve
        print("Billing restart:", "approved" if approve else "declined")
        response = client.post(
            f"{RUNS}/{run['run_id']}/continue",
            data={
                "tools": json.dumps(tools),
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
    parser.add_argument(
        "--approve", action="store_true", help="Allow the simulated billing restart."
    )
    args = parser.parse_args()
    if args.demo:
        run_demo(args.approve)
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
