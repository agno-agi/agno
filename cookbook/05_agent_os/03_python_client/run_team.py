"""Ask the research team for a reading plan. Try --stream for live text.

Start _server.py with OPENAI_API_KEY in another terminal.
"""

import argparse
import asyncio

from agno.client import AgentOSClient
from agno.run.team import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunContentEvent,
    RunErrorEvent,
)


async def main(stream: bool) -> None:
    client = AgentOSClient(base_url="http://127.0.0.1:7778")
    question = (
        "Ask the assistant to suggest three topics for a workshop on meteor showers."
    )

    if not stream:
        run = await client.run_team("research-team", question)
        run.raise_for_status()
        print(run.content)
        return

    # Stream the team's reply, leaving out the member's intermediate answers.
    # Finish reading the stream so the HTTP connection closes cleanly.
    completed = False
    error = None
    async for event in client.run_team_stream("research-team", question):
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            error = event.content or "Team run failed."
        elif isinstance(event, RunCancelledEvent):
            error = "Team run cancelled."
        elif isinstance(event, RunCompletedEvent):
            completed = True
    print()
    if error:
        raise RuntimeError(error)
    if not completed:
        raise RuntimeError("The stream ended without a final result.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stream", action="store_true")
    asyncio.run(main(parser.parse_args().stream))
