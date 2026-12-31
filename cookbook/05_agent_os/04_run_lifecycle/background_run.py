"""Start a background run and retrieve the answer using its run and session IDs.

Set OPENAI_API_KEY and start this server. Run the same file in another
terminal with --demo to submit a question.
"""

import argparse
import time
from uuid import uuid4

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
AGENT_ID = "background-run-agent"
RUNS = f"/agents/{AGENT_ID}/runs"


def app() -> FastAPI:
    agent = Agent(
        id=AGENT_ID,
        name="Background Run Agent",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(id="background-run-db", db_file="tmp/agent_os_background_run.db"),
    )
    return AgentOS(id="background-run-os", agents=[agent]).get_app()


def run_demo() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=30) as client:
        response = client.post(
            RUNS,
            data={
                "message": "Why do meteors glow? Explain in two sentences.",
                "background": "true",
                "stream": "false",
                "session_id": str(uuid4()),
            },
        )
        response.raise_for_status()
        run = response.json()
        path = f"{RUNS}/{run['run_id']}"
        params = {"session_id": run["session_id"]}
        print(f"HTTP {response.status_code}: {run['status']}")
        print("Run:", run["run_id"], "Session:", run["session_id"])

        deadline = time.monotonic() + 120
        while run["status"] in {"PENDING", "RUNNING"}:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Stopped waiting for {run['run_id']}.")
            time.sleep(0.5)
            response = client.get(path, params=params)
            response.raise_for_status()
            run = response.json()

        print("Saved status:", run["status"])
        if run["status"] == "ERROR":
            raise RuntimeError(run.get("content") or "The background run failed.")
        if run["status"] == "COMPLETED":
            print(run["content"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Call the running server.")
    if parser.parse_args().demo:
        run_demo()
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
