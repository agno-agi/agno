"""Send a release note or revise an existing session on release_editor.py."""

import argparse
import asyncio

from agno.client import AgentOSClient


async def edit(session_id: str | None) -> None:
    client = AgentOSClient(base_url="http://127.0.0.1:7777")
    message = (
        "Rewrite the last revision in the active voice."
        if session_id
        else "Edit this release note. In version 2.4 we added the ability to export sessions."
    )
    response = await client.run_agent(
        agent_id="release-editor",
        message=message,
        user_id="customer-42",
        session_id=session_id,
    )
    response.raise_for_status()
    print(response.content)
    print(f"Session: {response.session_id}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--session", help="Continue a release note using its session ID."
    )
    asyncio.run(edit(parser.parse_args().session))
