"""Continue an A2A conversation with the context ID from the first reply.

Start basic.py on port 7779 with OPENAI_API_KEY set. Run this file in a
second terminal. Try --code maple-17 and check the follow-up answer.
"""

import argparse
import asyncio

from agno.client.a2a import A2AClient
from agno.exceptions import RemoteServerUnavailableError

AGENT_URL = "http://127.0.0.1:7779/a2a/agents/a2a-assistant"


async def run_client(code: str) -> None:
    client = A2AClient(AGENT_URL, timeout=60)

    first = await client.send_message(
        f"My project code is {code}. Acknowledge it in one sentence."
    )
    if not first.is_completed:
        raise RuntimeError(f"Initial A2A task ended with status {first.status}")

    if not first.context_id:
        raise RuntimeError("The first reply has no context ID for the follow-up.")
    print("Context ID:", first.context_id)
    print("First reply:", first.content)

    follow_up = await client.send_message(
        "What project code did I ask you to remember? Reply with only the code.",
        context_id=first.context_id,
    )
    if not follow_up.is_completed:
        raise RuntimeError(f"Follow-up A2A task ended with status {follow_up.status}")
    if follow_up.context_id != first.context_id:
        raise RuntimeError("The server did not preserve the A2A context ID")
    print("Task IDs:", first.task_id, follow_up.task_id)
    print(f"Follow-up: {follow_up.content}")
    print("Stream: ", end="", flush=True)

    final_status = None
    async for event in client.stream_message(
        "Use the project code in a one-line release note.",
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--code", default="cedar-42", help="Use a fictional project code."
    )
    args = parser.parse_args()
    try:
        asyncio.run(run_client(args.code))
    except RemoteServerUnavailableError as error:
        raise SystemExit(
            f"Cannot reach {AGENT_URL}. Start basic.py on port 7779."
        ) from error
