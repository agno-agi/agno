"""
Steer an AgentOS run while it executes
======================================

Start a streaming run, send it a message while a tool is running, and watch
the run take the message in. The steer route answers 202 with a steer_id; the
run emits RunSteered once the message is in front of the model.

A run takes a steer in after the tool batch it is running, or once the model
has answered when no tool is running. A steer for a run that is not executing
is refused with 409: send that input as a new run instead.

If the response includes `can_interrupt: true`, you can stop waiting. POST
`{"steer_id": steer_id, "interrupt": "true"}` as form data to the same URL.
A 409 means the steer is no longer pending. Do not resend the message.

Prerequisites: OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/04_run_lifecycle/steer_run.py
Try: Run this file with --demo in another terminal
"""

import argparse
import asyncio
import json
from typing import Any, AsyncIterator

import httpx
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS

# ---------------------------------------------------------------------------
# Create Steerable AgentOS
# ---------------------------------------------------------------------------

BASE_URL = "http://localhost:7777"
AGENT_ID = "research-agent"
SESSION_ID = "steer-run-session"
STEER = "Change of plan: skip the report and reply with a two-line summary."

db = SqliteDb(
    id="steer-run-db",
    db_file="tmp/agent_os_steer_run.db",
)


async def research_topic(topic: str) -> str:
    """Research a topic and return notes on it. Takes a few seconds."""
    await asyncio.sleep(5)
    return f"Notes on {topic}: three recent sources found."


research_agent = Agent(
    id=AGENT_ID,
    name="Research Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[research_topic],
    instructions=[
        "Research each topic you are asked about with research_topic, one call per topic.",
        "Then write a report with a section per topic.",
    ],
)

agent_os = AgentOS(
    id="steer-run-os",
    agents=[research_agent],
)
app = agent_os.get_app()


async def iter_sse(response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
    """Yield JSON payloads from an SSE response."""
    data_lines: list[str] = []
    async for line in response.aiter_lines():
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
        elif line == "" and data_lines:
            raw_data = "\n".join(data_lines)
            data_lines = []
            if raw_data != "[DONE]":
                yield json.loads(raw_data)


async def run_demo() -> None:
    """Start a streaming run and steer it while its first tool call is running."""
    run_id: str | None = None
    steer_id: str | None = None
    taken_in = False

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=120.0) as client:
        async with client.stream(
            "POST",
            f"/agents/{AGENT_ID}/runs",
            data={
                "message": "Research solar power, then wind power.",
                "stream": "true",
                "session_id": SESSION_ID,
            },
        ) as response:
            response.raise_for_status()
            async for event in iter_sse(response):
                name = event.get("event")
                run_id = event.get("run_id") or run_id
                if name == "ToolCallStarted":
                    tool = event.get("tool") or {}
                    print(f"[TOOL] {tool.get('tool_name')}({tool.get('tool_args')})")
                    if steer_id is None:
                        # The run is executing a tool: the steer is held until the batch is done.
                        steered = await client.post(
                            f"/agents/{AGENT_ID}/runs/{run_id}/steer",
                            data={"input": STEER},
                            params={"session_id": SESSION_ID},
                        )
                        if steered.status_code != 202:
                            raise RuntimeError(
                                f"Expected HTTP 202 for a steer, got {steered.status_code}: {steered.text}"
                            )
                        steer_id = steered.json()["steer_id"]
                        print(
                            f"[STEER] Accepted: HTTP {steered.status_code}, steer_id={steer_id}"
                        )
                elif name == "RunSteered":
                    taken_in = event.get("steer_id") == steer_id
                    print(f"[STEERED] The run took in: {event.get('content')}")
                elif name == "RunContent" and event.get("content"):
                    print(event["content"], end="", flush=True)
                elif name == "RunCompleted":
                    print()

        if not taken_in:
            # A run that completes without RunSteered for the steer did not take it in.
            raise RuntimeError(
                "The run completed without taking the steer in; send it as a new run."
            )

        # The run has completed, so it can no longer be steered.
        late = await client.post(
            f"/agents/{AGENT_ID}/runs/{run_id}/steer",
            data={"input": "One more thing."},
            params={"session_id": SESSION_ID},
        )
        print(f"Steer after completion: HTTP {late.status_code}")


# ---------------------------------------------------------------------------
# Run Steering Demo
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Call an AgentOS server already running at http://localhost:7777.",
    )
    args = parser.parse_args()

    if args.demo:
        asyncio.run(run_demo())
    else:
        agent_os.serve(app=app)
