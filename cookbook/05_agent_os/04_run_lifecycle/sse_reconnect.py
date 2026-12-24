"""Disconnect from a background run and pick up at the next server-sent event."""

import argparse
import asyncio
import json
from collections.abc import AsyncIterator
from uuid import uuid4

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI

BASE_URL = "http://127.0.0.1:7777"
RUNS = "/agents/resumable-stream-agent/runs"


@tool(requires_confirmation=True)
def reserve_trip(destination: str) -> str:
    """Simulate a reservation. No booking is made."""
    return f"Simulated a trip to {destination}."


def app() -> FastAPI:
    db = SqliteDb(id="resumable-stream-db", db_file="tmp/agent_os_sse_reconnect.db")
    agent = Agent(
        id="resumable-stream-agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[reserve_trip],
        instructions="""Use reserve_trip only for an explicit booking request.
After confirmation, summarize the result. Keep replies to two sentences.""",
    )
    return AgentOS(id="resumable-stream-os", agents=[agent], db=db).get_app()


async def events(response: httpx.Response) -> AsyncIterator[dict]:
    """Read the JSON data lines in an AgentOS event stream."""
    response.raise_for_status()
    if "text/event-stream" not in response.headers.get("content-type", ""):
        raise RuntimeError("The server did not return an event stream.")
    async for line in response.aiter_lines():
        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
            continue
        event = json.loads(line[5:])
        if event["event"] in {"error", "RunError", "RunCancelled"}:
            raise RuntimeError(
                event.get("error") or event.get("content") or event["event"]
            )
        yield event


async def request_trip(client: httpx.AsyncClient, session_id: str) -> dict:
    data = {
        "message": "Reserve a demonstration trip to Kyoto.",
        "session_id": session_id,
        "stream": "true",
    }
    paused = None
    async with client.stream("POST", RUNS, data=data) as response:
        async for event in events(response):
            if event["event"] == "RunPaused":
                paused = event
    if not paused or len(paused.get("tools") or []) != 1:
        raise RuntimeError("The agent did not pause for one booking.")

    request = paused["tools"][0]
    if (
        request.get("tool_name") != "reserve_trip"
        or request.get("tool_args") != {"destination": "Kyoto"}
        or not request.get("requires_confirmation")
    ):
        raise RuntimeError("Only the simulated trip to Kyoto can be confirmed.")
    request["confirmed"] = True
    print("Confirmed the simulated Kyoto trip.")
    return paused


async def reconnect(client: httpx.AsyncClient, mode: str) -> None:
    session_id = str(uuid4())
    data = {"session_id": session_id, "background": "true", "stream": "true"}
    if mode == "continue":
        paused = await request_trip(client, session_id)
        path = f"{RUNS}/{paused['run_id']}/continue"
        data["tools"] = json.dumps(paused["tools"])
    else:
        path = RUNS
        data["message"] = "Why should a streaming client remember its last event index?"

    # Leaving the response context closes the connection while the run continues.
    async with client.stream("POST", path, data=data) as response:
        async for event in events(response):
            if event.get("event_index") is not None:
                run_id = event["run_id"]
                last_index = event["event_index"]
                print(f"Disconnected from {run_id} after event {last_index}.")
                break
        else:
            raise RuntimeError("No indexed event arrived before the stream ended.")

    cursor = {"session_id": session_id, "last_event_index": str(last_index)}
    async with client.stream(
        "POST", f"{RUNS}/{run_id}/resume", data=cursor
    ) as response:
        async for event in events(response):
            if event.get("event_index") is not None:
                print(f"Event {event['event_index']}: {event['event']}")
            if event["event"] == "RunCompleted":
                print(event["content"])
                return
    raise RuntimeError("The reconnected stream closed without a final reply.")


async def main(mode: str) -> None:
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=120) as client:
        await reconnect(client, mode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        choices=("run", "continue"),
        help="Resume a new run or a confirmed tool call.",
    )
    args = parser.parse_args()
    if args.demo:
        asyncio.run(main(args.demo))
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
