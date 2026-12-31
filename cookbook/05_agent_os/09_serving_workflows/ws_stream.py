"""Follow a release note from draft to final edit over the basic.py WebSocket."""

import asyncio
import json
import os
from uuid import uuid4

import websockets

WS_URL = os.getenv("AGENT_OS_WS_URL", "ws://127.0.0.1:7777/workflows/ws")


def parse_message(message: str | bytes) -> dict:
    """Control messages are JSON. Workflow events can use SSE framing."""
    if isinstance(message, bytes):
        message = message.decode("utf-8")
    for line in message.splitlines():
        if line.startswith("data:"):
            return json.loads(line[5:])
    return json.loads(message)


async def stream_workflow() -> None:
    async with websockets.connect(WS_URL, open_timeout=30) as socket:
        greeting = parse_message(await asyncio.wait_for(socket.recv(), timeout=30))
        if greeting.get("event") != "connected" or greeting.get("requires_auth"):
            raise RuntimeError(
                "Start basic.py and connect to its local workflow socket."
            )

        await socket.send(
            json.dumps(
                {
                    "action": "start-workflow",
                    "workflow_id": "release-notes-workflow",
                    "message": "AgentOS now starts faster and explains failed health checks.",
                    "session_id": str(uuid4()),
                }
            )
        )

        while True:
            event = parse_message(await asyncio.wait_for(socket.recv(), timeout=180))
            kind = event.get("event")
            if kind == "StepStarted":
                print(f"Event {event['event_index']}: {event['step_name']}")
            elif kind == "WorkflowCompleted":
                print(event["content"])
                print(f"Finished run: {event['run_id']}")
                return
            elif kind in {"WorkflowCancelled", "WorkflowError", "error"}:
                raise RuntimeError(event.get("error") or event.get("reason") or kind)


if __name__ == "__main__":
    asyncio.run(stream_workflow())
