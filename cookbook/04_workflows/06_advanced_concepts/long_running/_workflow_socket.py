"""Start a local workflow and decode the two WebSocket frame formats."""

import asyncio
import json

import websockets

URL = "ws://127.0.0.1:7777/workflows/ws"
WORKFLOW_ID = "content-creation-workflow"


async def receive(socket) -> dict:
    message = await asyncio.wait_for(socket.recv(), timeout=10)
    # The first connection streams SSE frames. Reconnect sends plain JSON.
    if message.startswith("event:"):
        message = message.partition("data: ")[2]
    event = json.loads(message)
    if event["event"] in {
        "error",
        "auth_required",
        "WorkflowError",
        "WorkflowCancelled",
    } or event.get("requires_auth"):
        raise RuntimeError(event)
    return event


async def start_workflow(topic: str, *, until: str) -> dict:
    """Disconnect at a particular event and return the details needed to reconnect."""
    async with websockets.connect(URL, proxy=None) as socket:
        await receive(socket)  # Connection greeting
        await socket.send(
            json.dumps(
                {
                    "action": "start-workflow",
                    "workflow_id": WORKFLOW_ID,
                    "message": topic,
                }
            )
        )
        while True:
            event = await receive(socket)
            print(f"Live {event['event_index']} {event['event']}")
            if event["event"] == until:
                return event
            if event["event"] == "WorkflowCompleted":
                raise RuntimeError(f"Workflow finished before {until}")
