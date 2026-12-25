"""Supply a robot name to an instruction template through a run request."""

import argparse
import json
import os

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
AGENT_ID = "dependency-aware-agent"
RUNS = f"/agents/{AGENT_ID}/runs"


def app() -> FastAPI:
    db = SqliteDb(id="dependencies-db", db_file="tmp/agent_os_dependencies.db")
    agent = Agent(
        id=AGENT_ID,
        name="Dependency-Aware Story Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Write one sentence about a robot named {robot_name}.
Use that exact name in the story.""",
    )
    server = AgentOS(id="dependencies-os", db=db, agents=[agent], telemetry=False)
    return server.get_app()


def run_demo() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        response = client.post(
            RUNS,
            data={
                "message": "Write the robot story.",
                "dependencies": json.dumps({"robot_name": "Anna"}),
                "stream": "false",
            },
        )
        response.raise_for_status()
        run = response.json()
        if run.get("status") != "COMPLETED":
            raise RuntimeError(f"Story run ended with {run.get('status')}.")
        print("Story:", run["content"])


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
