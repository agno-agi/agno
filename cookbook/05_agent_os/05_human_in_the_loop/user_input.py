"""Fill in a trip survey as a team member pauses for input.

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
TEAM_ID = "trip-planning-team"
RUNS = f"/teams/{TEAM_ID}/runs"


@tool(requires_user_input=True, user_input_fields=["name"])
def collect_name(name: str = "") -> str:
    """Record the traveller's name."""
    return f"Traveller: {name}"


@tool(requires_user_input=True, user_input_fields=["destination", "budget"])
def collect_preferences(destination: str = "", budget: str = "") -> str:
    """Record the traveller's destination and budget."""
    return f"Destination: {destination}, budget: {budget}"


def app() -> FastAPI:
    db = SqliteDb(id="user-input-db", db_file="tmp/agent_os_hitl_user_input.db")
    survey = Agent(
        id="trip-survey-agent",
        name="Trip Survey Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[collect_name, collect_preferences],
        instructions="""\
Call collect_name first. Wait for its result, then call collect_preferences.
Use the tools to ask the questions. Summarize the traveller's answers.""",
    )
    team = Team(
        id=TEAM_ID,
        name="Trip Planning Team",
        model="openai:gpt-6.1-terra",
        db=db,
        members=[survey],
        instructions="Delegate the survey to the Trip Survey Agent and report the answers.",
        store_member_responses=True,
    )
    return AgentOS(id="user-input-os", db=db, agents=[survey], teams=[team]).get_app()


def run_demo(destination: str) -> None:
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        response = client.post(
            RUNS,
            data={
                "message": "Collect the details for a restaurant trip.",
                "stream": "false",
            },
        )
        response.raise_for_status()
        run = response.json()
        answers = {"name": "Ada", "destination": destination, "budget": "2500 USD"}
        # Each field can be supplied once, even if the agent repeats a question.
        while run["status"] == "PAUSED":
            resolved = []
            for item in run.get("requirements") or []:
                question = RunRequirement.from_dict(item)
                # Later pauses include answers from previous rounds.
                if question.is_resolved():
                    continue
                fields = {field.name for field in question.user_input_schema or []}
                if not fields or not fields.issubset(answers):
                    raise ValueError(f"Unknown or repeated survey fields: {fields}")
                values = {name: answers.pop(name) for name in fields}
                question.provide_user_input(values)
                print("Provided:", values)
                resolved.append(question.to_dict())
            if not resolved:
                raise ValueError("The paused run has no open questions.")
            response = client.post(
                f"{RUNS}/{run['run_id']}/continue",
                data={
                    "requirements": json.dumps(resolved),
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
        "--destination", default="Kyoto", help="Sample destination for the survey."
    )
    args = parser.parse_args()
    if args.demo:
        run_demo(args.destination)
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
