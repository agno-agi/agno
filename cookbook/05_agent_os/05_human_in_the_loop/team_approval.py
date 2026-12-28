"""Review a team leader's release or a member's database change.

Start the server with OPENAI_API_KEY. Run the same file with --demo to
decline the simulated release. Add --member for the index or --approve to allow it.
"""

import argparse

import httpx
import uvicorn
from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team
from agno.tools import tool
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
LEADER_TEAM_ID = "leader-approval-team"
MEMBER_TEAM_ID = "member-approval-team"


@approval(type="required")
@tool()
def approve_release(service: str, version: str) -> str:
    """Simulate a release after approval."""
    return f"Simulated release of {service} {version}."


@approval(type="required")
@tool()
def approve_database_change(change: str) -> str:
    """Simulate a database change after approval."""
    return f"Simulated change: {change}."


def app() -> FastAPI:
    db = SqliteDb(id="team-approval-db", db_file="tmp/agent_os_team_approval.db")
    specialist = Agent(
        id="database-specialist",
        name="Database Specialist",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[approve_database_change],
        instructions="Call approve_database_change with the exact change requested.",
    )
    releases = Team(
        id=LEADER_TEAM_ID,
        name="Leader Approval Team",
        model="openai:gpt-6.1-terra",
        db=db,
        members=[],
        tools=[approve_release],
        instructions="Call approve_release with the service and version requested.",
    )
    changes = Team(
        id=MEMBER_TEAM_ID,
        name="Member Approval Team",
        model="openai:gpt-6.1-terra",
        db=db,
        members=[specialist],
        instructions="Delegate the exact change to the Database Specialist.",
        store_member_responses=True,
    )
    return AgentOS(
        id="team-approval-os", db=db, agents=[specialist], teams=[releases, changes]
    ).get_app()


def run_demo(member: bool, approve: bool) -> None:
    if member:
        team_id = MEMBER_TEAM_ID
        message = "Request this exact database change: Add an index to invoices"
        tool_name = "approve_database_change"
        arguments = {"change": "Add an index to invoices"}
    else:
        team_id = LEADER_TEAM_ID
        message = "Release billing version 3.1.0."
        tool_name = "approve_release"
        arguments = {"service": "billing", "version": "3.1.0"}

    runs = f"/teams/{team_id}/runs"
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        response = client.post(runs, data={"message": message, "stream": "false"})
        response.raise_for_status()
        run = response.json()
        if run["status"] == "COMPLETED":
            print("Answered without a pause:", run.get("content"))
            return
        if run["status"] != "PAUSED":
            raise RuntimeError(
                f"Run stopped with {run['status']}: {run.get('content')}"
            )
        pending = run.get("requirements") or []
        if len(pending) != 1:
            raise ValueError("Review one approval at a time.")
        request = pending[0]
        # A delegated tool has its own run ID. Continue the parent team in either case.
        owner_run_id = request["member_run_id"] if member else run["run_id"]
        approval_id = request["tool_execution"]["approval_id"]
        response = client.get(f"/approvals/{approval_id}")
        response.raise_for_status()
        record = response.json()
        if (
            record["run_id"] != owner_run_id
            or record["session_id"] != run["session_id"]
            or record["tool_name"] != tool_name
            or record["tool_args"] != arguments
            or record["status"] != "pending"
            or record["approval_type"] != "required"
        ):
            raise ValueError("The pending approval does not match this request.")

        print("Tool owner:", record["source_name"], tool_name, arguments)
        decision = "approved" if approve else "rejected"
        response = client.post(
            f"/approvals/{approval_id}/resolve",
            json={"status": decision, "resolved_by": "cookbook-admin"},
        )
        response.raise_for_status()
        print("Decision:", response.json()["status"])
        response = client.post(
            f"{runs}/{run['run_id']}/continue",
            data={"session_id": run["session_id"], "stream": "false"},
        )
        response.raise_for_status()
        result = response.json()
        if result["status"] != "COMPLETED":
            raise RuntimeError(
                f"Run stopped with {result['status']}: {result.get('content')}"
            )
        print(result["status"], result.get("content"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Call the running server.")
    parser.add_argument(
        "--member", action="store_true", help="Review the database specialist's tool."
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="Approve the simulation instead of declining.",
    )
    args = parser.parse_args()
    if args.demo:
        run_demo(args.member, args.approve)
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
