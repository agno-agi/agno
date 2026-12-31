"""Rebuild a lost workflow view from the first buffered event. Start server.py first."""

import asyncio
import json

import websockets
from _workflow_socket import URL, WORKFLOW_ID, receive, start_workflow


async def main() -> None:
    last = await start_workflow("start a community garden", until="StepStarted")
    # Simulate a page reload that lost the local event history.
    await asyncio.sleep(1)

    print(
        "Reconnecting without a cursor. Rebuild the view from the first buffered event."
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
                    "last_event_index": None,
                }
            )
        )
        while True:
            event = await receive(socket)
            if event["event"] == "catch_up":
                print(
                    f"catch_up: rebuilding from {event['missed_events']} buffered events"
                )
            elif "event_index" in event:
                print(f"Received {event['event_index']} {event['event']}")
            else:
                print(event["event"], event["message"])
            if event["event"] == "WorkflowCompleted":
                print(event["content"])
                return


if __name__ == "__main__":
    asyncio.run(main())
