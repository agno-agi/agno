"""Ask basic.py for one release note, optionally streaming progress with --stream."""

import argparse
import json
import os
from uuid import uuid4

import httpx

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")
RUNS = "/workflows/release-notes-workflow/runs"


def read_stream(response: httpx.Response) -> dict:
    if "text/event-stream" not in response.headers.get("content-type", ""):
        raise RuntimeError("The workflow did not return an event stream.")

    # Finish reading the stream so the server can persist the run.
    completed = None
    for line in response.iter_lines():
        if not line.startswith("data:"):
            continue
        event = json.loads(line[5:])
        if event["event"] == "StepStarted":
            print(f"Working on {event['step_name']}")
        elif event["event"] == "WorkflowCompleted":
            completed = event
        elif event["event"] in {"WorkflowCancelled", "WorkflowError"}:
            raise RuntimeError(
                event.get("error") or event.get("reason") or event["event"]
            )
    if completed is None:
        raise RuntimeError("The stream closed before the workflow finished.")
    return completed


def write_release_note(client: httpx.Client, stream: bool) -> None:
    session_id = str(uuid4())
    data = {
        "message": "AgentOS now starts faster and explains failed health checks.",
        "session_id": session_id,
        "stream": str(stream).lower(),
    }
    if stream:
        with client.stream("POST", RUNS, data=data) as response:
            response.raise_for_status()
            result = read_stream(response)
    else:
        response = client.post(RUNS, data=data)
        response.raise_for_status()
        result = response.json()
        if result["status"] != "COMPLETED":
            raise RuntimeError(f"Workflow stopped: {result['status']}")

    print(result["content"])
    history = client.get(RUNS, params={"session_id": session_id})
    history.raise_for_status()
    for run in history.json():
        print(f"Saved run: {run['run_id']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Show each step as it starts."
    )
    args = parser.parse_args()
    with httpx.Client(base_url=BASE_URL, timeout=180.0) as client:
        write_release_note(client, args.stream)
