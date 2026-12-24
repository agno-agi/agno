"""Resolve a deployment approval, then resume the paused agent."""

import argparse
import os
from uuid import uuid4

import httpx
import uvicorn
from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")
AGENT_ID = "approval-record-agent"


@approval(type="required")
@tool()
def deploy_release(service: str, version: str) -> str:
    """Simulate a release without contacting a deployment service."""
    return f"Simulated deployment of {service} {version}"


def app() -> FastAPI:
    db = SqliteDb(
        id="approval-record-db",
        db_file="tmp/agent_os_required_approval.db",
        approvals_table="approvals",
    )
    agent = Agent(
        id=AGENT_ID,
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[deploy_release],
        instructions="""Call deploy_release once with the exact service and version numbers.
After the operator's decision, report the outcome without retrying.""",
    )
    return AgentOS(id="approval-record-os", db=db, agents=[agent]).get_app()


def review_deployment(client: httpx.Client, approve: bool) -> None:
    runs = f"/agents/{AGENT_ID}/runs"
    response = client.post(
        runs,
        data={
            "message": "Simulate deploying service billing, version 2.4.1.",
            "session_id": str(uuid4()),
            "stream": "false",
        },
    )
    response.raise_for_status()
    run = response.json()
    if run["status"] != "PAUSED":
        raise RuntimeError("The agent did not pause for review.")

    response = client.get(
        "/approvals",
        params={
            "run_id": run["run_id"],
            "status": "pending",
            "approval_type": "required",
        },
    )
    response.raise_for_status()
    records = response.json()["data"]
    if len(records) != 1:
        raise RuntimeError("This demo can review one deployment at a time.")

    record = records[0]
    if record["tool_name"] != "deploy_release" or record["tool_args"] != {
        "service": "billing",
        "version": "2.4.1",
    }:
        raise RuntimeError(
            "Only the simulated billing 2.4.1 deployment can be reviewed."
        )

    decision = "approved" if approve else "rejected"
    response = client.post(
        f"/approvals/{record['id']}/resolve",
        json={"status": decision, "resolved_by": "cookbook-admin"},
    )
    response.raise_for_status()
    print(f"Approval {record['id']}: {response.json()['status']}")

    # Resolving the record and resuming the agent are separate actions.
    response = client.post(
        f"{runs}/{run['run_id']}/continue",
        data={"session_id": run["session_id"], "stream": "false"},
    )
    response.raise_for_status()
    result = response.json()
    if result["status"] != "COMPLETED":
        raise RuntimeError(f"Agent stopped: {result['status']}")
    print(result["content"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Decline the simulated deployment by default.",
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Approve the simulated deployment instead.",
    )
    args = parser.parse_args()
    if args.demo or args.approve:
        with httpx.Client(base_url=BASE_URL, timeout=120) as client:
            review_deployment(client, args.approve)
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
