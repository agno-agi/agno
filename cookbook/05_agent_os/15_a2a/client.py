"""
Call an A2A Agent with the First-Party Client
=============================================

Use `A2AClient` to send a message, thread a returned `context_id` into a
follow-up, stream another turn, and handle an unavailable server. The client
base URL is the entity root, which is the entity's A2A endpoint.

Prerequisites: Start basic.py on port 7779
Run: .venvs/demo/bin/python cookbook/05_agent_os/15_a2a/client.py
Try: Observe POST http://127.0.0.1:7779/a2a/agents/a2a-assistant for both the send and the stream calls
"""

import asyncio

from agno.client.a2a import A2AClient
from agno.exceptions import RemoteServerUnavailableError

# ---------------------------------------------------------------------------
# Create A2A Clients
# ---------------------------------------------------------------------------

AGENT_URL = "http://127.0.0.1:7779/a2a/agents/a2a-assistant"


async def run_client() -> None:
    """Exercise send, multi-turn context, streaming, and connection failure."""
    client = A2AClient(AGENT_URL, timeout=60)

    first = await client.send_message(
        "Remember that my project code is cedar-42. Confirm that you stored it."
    )
    if not first.is_completed:
        raise RuntimeError(f"Initial A2A task ended with status {first.status}")

    follow_up = await client.send_message(
        "What project code did I ask you to remember? Reply with only the code.",
        context_id=first.context_id,
    )
    if not follow_up.is_completed:
        raise RuntimeError(f"Follow-up A2A task ended with status {follow_up.status}")
    if follow_up.context_id != first.context_id:
        raise RuntimeError("The server did not preserve the A2A context ID")
    print(f"Initial task: {first.task_id}")
    print(f"Context ID: {first.context_id}")
    print(f"Follow-up: {follow_up.content}")
    print("Stream: ", end="", flush=True)

    final_status = None
    async for event in client.stream_message(
        "Explain in one sentence why context IDs matter.",
        context_id=first.context_id,
    ):
        if event.is_content and event.content:
            print(event.content, end="", flush=True)
        if event.is_final:
            final_status = event.status or event.event_type
    print()
    if final_status != "completed":
        raise RuntimeError(f"A2A stream did not complete. Last status: {final_status}")


if __name__ == "__main__":
    try:
        asyncio.run(run_client())
    except RemoteServerUnavailableError as error:
        raise SystemExit(
            f"Cannot reach {AGENT_URL}. Start basic.py on port 7779."
        ) from error
