"""Request cancellation and see which state AgentOS saved.

Set OPENAI_API_KEY and start this server. Run the same file in another
terminal with --demo to start and cancel a run.
"""

import argparse
import time

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
AGENT_ID = "cancellable-agent"
RUNS = f"/agents/{AGENT_ID}/runs"


def app() -> FastAPI:
    agent = Agent(
        id=AGENT_ID,
        name="Cancellable Agent",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(id="cancel-run-db", db_file="tmp/agent_os_cancel_run.db"),
    )
    return AgentOS(id="cancel-run-os", agents=[agent]).get_app()


def run_demo() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=30) as client:
        response = client.post(
            RUNS,
            data={
                "message": "Write a short field guide to observing a meteor shower, with five practical tips.",
                "background": "true",
                "stream": "false",
            },
        )
        response.raise_for_status()
        run = response.json()
        path = f"{RUNS}/{run['run_id']}"
        params = {"session_id": run["session_id"]}
        print(f"HTTP {response.status_code}: {run['status']}")
        print("Run:", run["run_id"], "Session:", run["session_id"])

        # The server can accept the request before cancellation takes effect.
        cancellation = client.post(f"{path}/cancel", params=params)
        cancellation.raise_for_status()
        print("Cancellation requested.")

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
        if run.get("cancellation_stage"):
            print("Cancellation stage:", run["cancellation_stage"])
        if run["status"] == "COMPLETED":
            print("The run finished before cancellation took effect.")
        if run.get("content"):
            print(run["content"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Call the running server.")
    if parser.parse_args().demo:
        run_demo()
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
