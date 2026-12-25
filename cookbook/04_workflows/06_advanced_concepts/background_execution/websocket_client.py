"""Authenticate to the local book club server and follow one workflow at a time."""

import asyncio
import json
import os
from argparse import ArgumentParser

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

PORT = 8000
TIMEOUT = 10


def decode_event(frame: str | bytes) -> dict:
    if not isinstance(frame, str):
        raise ValueError("Expected a text frame.")
    # The server sends JSON acknowledgements and Agno sends SSE-formatted events.
    if frame.startswith("event:"):
        _, separator, frame = frame.partition("\ndata: ")
        if not separator:
            raise ValueError("Missing event data.")
    event = json.loads(frame)
    if not isinstance(event, dict):
        raise ValueError("Expected a JSON object.")
    return event


async def follow(title: str, key: str) -> None:
    url = f"ws://127.0.0.1:{PORT}/ws"
    async with connect(url, proxy=None, open_timeout=3, close_timeout=2) as socket:
        if socket.remote_address != ("127.0.0.1", PORT):
            raise RuntimeError("Expected the local workflow server.")
        await socket.send(json.dumps({"action": "authenticate", "token": key}))
        if decode_event(await socket.recv()).get("event") != "authenticated":
            raise RuntimeError("Authentication failed.")

        await socket.send(json.dumps({"action": "start-workflow", "message": title}))
        started = decode_event(await socket.recv())
        run_id = started.get("run_id")
        if started.get("event") != "workflow_initiated" or not run_id:
            raise RuntimeError("Missing workflow acknowledgement.")
        print("Run", run_id)

        async for frame in socket:
            event = decode_event(frame)
            if event.get("run_id") != run_id:
                raise RuntimeError("Unexpected workflow run.")
            name = event.get("event")
            print(name, event.get("step_name", ""))
            if name == "WorkflowCompleted":
                if not event.get("content"):
                    raise RuntimeError("The workflow returned no announcement.")
                print(event["content"])
                return
            if name in {
                "StepError",
                "WorkflowError",
                "WorkflowCancelled",
                "WorkflowPaused",
            }:
                raise RuntimeError("The workflow stopped before completion.")
        raise RuntimeError("Connection closed before completion.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("-m", "--message", default="The Wind in the Willows")
    options.add_argument("-i", "--interactive", action="store_true")
    args = parser.parse_args()
    key = os.getenv("WORKFLOW_DEMO_KEY", "")
    if len(key.strip()) < 24:
        raise SystemExit(
            "Set WORKFLOW_DEMO_KEY to the same random value as the server."
        )

    while True:
        title = (
            input("Book title (blank to quit): ") if args.interactive else args.message
        )
        if args.interactive and not title.strip():
            break
        if not 1 <= len(title.strip()) <= 120:
            raise SystemExit("Enter a book title of 1 to 120 characters.")
        try:
            asyncio.run(asyncio.wait_for(follow(title.strip(), key), timeout=TIMEOUT))
        except asyncio.TimeoutError as exc:
            raise SystemExit("Timed out waiting for the workflow.") from exc
        except (WebSocketException, OSError) as exc:
            raise SystemExit(
                "Connection failed. Check the local server and WORKFLOW_DEMO_KEY."
            ) from exc
        except (ValueError, RuntimeError) as exc:
            raise SystemExit("Could not verify a complete workflow response.") from exc
        if not args.interactive:
            break
