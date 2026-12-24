"""Resume a workflow after the last event you displayed. Start server.py first."""

import asyncio
import json

import websockets
from _workflow_socket import URL, WORKFLOW_ID, receive, start_workflow


async def main() -> None:
    last = await start_workflow("start a community garden", until="StepStarted")
    # Keep the cursor while the server finishes the first step.
    await asyncio.sleep(1)

    print(
        f"Reconnecting after event {last['event_index']}. Keep the events already displayed."
    )
    async with websockets.connect(URL, proxy=None) as socket:
        await receive(socket)  # Connection greeting
        await socket.send(
            json.dumps(
                {
                    "action": "reconnect",
                    "workflow_id": WORKFLOW_ID,
                    "run_id": last["run_id"],
                    "session_id": last["session_id"],
                    "last_event_index": last["event_index"],
                }
            )
        )
        while True:
            event = await receive(socket)
            if event["event"] == "catch_up":
                print(f"catch_up: restoring {event['missed_events']} missed events")
            elif "event_index" in event:
                print(f"Received {event['event_index']} {event['event']}")
            else:
                print(event["event"], event["message"])
            if event["event"] == "WorkflowCompleted":
                print(event["content"])
                return


if __name__ == "__main__":
    asyncio.run(main())
