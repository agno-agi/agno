"""Compare two cities, then branch from saved tool results with --demo."""

import argparse
import os
from uuid import uuid4

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
AGENT_ID = "checkpoint-agent"
RUNS = f"/agents/{AGENT_ID}/runs"


def get_city_fact(city: str) -> str:
    """Return a deterministic fact for a supported city."""
    facts = {
        "Kyoto": "Kyoto was Japan's imperial capital for more than one thousand years.",
        "Paris": "Paris is divided into 20 administrative arrondissements.",
    }
    return facts.get(city, f"No stored fact is available for {city}.")


def app() -> FastAPI:
    agent = Agent(
        id=AGENT_ID,
        name="Checkpoint Agent",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(id="checkpoint-run-db", db_file="tmp/agent_os_checkpoints.db"),
        checkpoint="tool-batch",
        tools=[get_city_fact],
        instructions="""\
Call get_city_fact for each city whose fact is missing.
Reuse facts already returned by the tool. Answer from those facts only.""",
    )
    return AgentOS(id="checkpoint-run-os", agents=[agent], telemetry=False).get_app()


def run_demo() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=120) as client:
        source = client.post(
            RUNS,
            data={
                "message": "Call get_city_fact for Paris and Kyoto, then compare the facts in one paragraph.",
                "session_id": str(uuid4()),
                "stream": "false",
            },
        )
        source.raise_for_status()
        run = source.json()
        if run.get("status") != "COMPLETED":
            raise RuntimeError(f"Source run ended with {run.get('status')}.")
        print("Comparison:", run["content"])

        path = f"{RUNS}/{run['run_id']}"
        timeline = client.get(
            f"{path}/checkpoints", params={"session_id": run["session_id"]}
        )
        timeline.raise_for_status()
        checkpoints = timeline.json()["checkpoints"]
        for item in checkpoints:
            print("Message", item["message_index"], item["reason"])

        # Use the last tool boundary before the final answer.
        indices = [
            item["message_index"] for item in checkpoints if not item["is_latest"]
        ]
        if not indices:
            raise RuntimeError(
                "No tool checkpoint. Check that the model used get_city_fact."
            )
        branch = client.post(
            f"{path}/continue",
            data={
                "session_id": run["session_id"],
                "continue_from": str(indices[-1]),
                "input": "Use the saved facts to discuss only Paris.",
                "stream": "false",
            },
        )
        branch.raise_for_status()
        result = branch.json()
        if result.get("status") != "COMPLETED":
            raise RuntimeError(f"Continuation ended with {result.get('status')}.")
        print("Source run:", run["run_id"])
        print("Branched at message:", indices[-1])
        print("New run:", result["run_id"])
        print("Paris:", result["content"])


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
