"""Stream a follow-up question in the same remote calculator session."""

import asyncio
from argparse import ArgumentParser
from uuid import uuid4

from agno.agent import RemoteAgent
from agno.run.agent import RunCompletedEvent, RunContentEvent, RunErrorEvent


async def main(base_url: str, describe: bool = False) -> None:
    assistant = RemoteAgent(base_url=base_url, agent_id="assistant-agent")
    config = await assistant.get_agent_config()
    print("Connected to", config.name)

    if describe:
        print("Agent ID", config.id)
        print(config.description)
        return

    user_id = f"reader-{uuid4()}"
    response = await assistant.arun(
        "Use the calculator to multiply 17 by 23.", user_id=user_id
    )
    response.raise_for_status()
    if not response.session_id:
        raise RuntimeError("The remote agent returned no session ID.")
    print("Session", response.session_id)
    print("First run", response.run_id, response.content)

    saw_text = False
    async for event in assistant.arun(
        "Use the calculator to add 1 to that result.",
        user_id=user_id,
        session_id=response.session_id,
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, RunContentEvent) and event.content:
            saw_text = True
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "Remote agent failed.")
        elif isinstance(event, RunCompletedEvent):
            if not saw_text and event.content:
                print(event.content, end="")
            print("\nFollow-up run", event.run_id)
            return
    raise RuntimeError("The remote agent stream ended without completion.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--gateway", action="store_true", help="Use the gateway on port 7777."
    )
    parser.add_argument(
        "--describe",
        action="store_true",
        help="Read the agent configuration without running it.",
    )
    args = parser.parse_args()
    port = 7777 if args.gateway else 7780
    asyncio.run(main(f"http://127.0.0.1:{port}", describe=args.describe))
