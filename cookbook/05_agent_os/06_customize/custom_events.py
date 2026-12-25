"""Stream a profile event populated from the client's session state."""

import argparse
import json
import os
from dataclasses import dataclass

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.run import RunContext
from agno.run.agent import CustomEvent
from agno.tools import tool
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
AGENT_ID = "customer-profile-agent"
RUNS = f"/agents/{AGENT_ID}/runs"


@dataclass
class CustomerProfileEvent(CustomEvent):
    """Send the requested sample profile to the client."""

    customer_name: str = ""
    customer_email: str = ""


@tool
async def get_customer_profile(run_context: RunContext):
    """Send a profile event using the request's session state."""
    state = run_context.session_state or {}
    yield CustomerProfileEvent(
        customer_name=state.get("customer_name", "Unknown"),
        customer_email=state.get("customer_email", "unknown@example.com"),
    )


def app() -> FastAPI:
    db = SqliteDb(id="custom-events-db", db_file="tmp/agent_os_custom_events.db")
    agent = Agent(
        id=AGENT_ID,
        name="Customer Profile Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[get_customer_profile],
        tool_call_limit=1,
        instructions="""\
Use get_customer_profile for the current customer.
Once the event is sent, acknowledge the lookup without repeating the email.""",
    )
    server = AgentOS(id="custom-events-os", db=db, agents=[agent], telemetry=False)
    return server.get_app()


def run_demo() -> None:
    profile = {"customer_name": "Sam Lee", "customer_email": "sam@example.com"}
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        with client.stream(
            "POST",
            RUNS,
            data={
                "message": "Get the current customer profile.",
                "session_state": json.dumps(profile),
                "stream": "true",
            },
        ) as response:
            response.raise_for_status()
            found = False
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                event = json.loads(line[5:])
                if event.get("event") == "RunError":
                    raise RuntimeError("The profile run failed.")
                if event.get("event") == "CustomEvent":
                    print(
                        "Profile event:",
                        event["customer_name"],
                        event["customer_email"],
                    )
                    found = True
            if not found:
                raise RuntimeError(
                    "No profile event arrived. Check that the model called the tool."
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo", action="store_true", help="Call a running server on port 7777."
    )
    if parser.parse_args().demo:
        run_demo()
    elif not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY on the server.")
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
