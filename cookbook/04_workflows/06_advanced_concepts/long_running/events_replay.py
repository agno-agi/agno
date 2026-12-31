"""Replay a completed run from the server's event buffer. Start server.py first."""

import asyncio
import json

import websockets
from _workflow_socket import URL, WORKFLOW_ID, receive, start_workflow


async def main() -> None:
    last = await start_workflow("start a community garden", until="WorkflowCompleted")
    # Wait briefly for the server to mark the buffered run complete.
    await asyncio.sleep(0.2)

    print(
        f"Run {last['run_id']} finished at event {last['event_index']}. Replaying the buffer."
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
            if event["event"] == "replay":
                print(f"replay: {event['total_events']} buffered events")
            elif "event_index" in event:
                print(f"Received {event['event_index']} {event['event']}")
            else:
                print(event["event"], event["message"])
            if event["event"] == "WorkflowCompleted":
                print(event["content"])
                return


if __name__ == "__main__":
    asyncio.run(main())
