"""Submit a background team run and retrieve it from a second client."""

import asyncio
from argparse import ArgumentParser

from agno.client import AgentOSClient

BASE_URL = "http://localhost:7778"
TEAM_ID = "research-team"


async def main() -> None:
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--submit-only", action="store_true", help="Print the ticket and exit."
    )
    mode.add_argument(
        "--resume",
        nargs=2,
        metavar=("RUN_ID", "SESSION_ID"),
        help="Read an existing run without submitting a new one.",
    )
    args = parser.parse_args()

    if args.resume:
        run_id, session_id = args.resume
    else:
        client = AgentOSClient(base_url=BASE_URL)
        ticket = await client.run_team(
            TEAM_ID, "Suggest three topics for an agent tutorial.", background=True
        )
        run_id, session_id = ticket.run_id, ticket.session_id
        if not run_id or not session_id:
            raise RuntimeError("The server did not return both ticket IDs.")
        print("Run ID:", run_id)
        print("Session ID:", session_id)
        if args.submit_only:
            return

    reader = AgentOSClient(base_url=BASE_URL)
    current = await reader.get_team_run(TEAM_ID, run_id, session_id)
    print("Current status:", current.status)
    run = await reader.wait_for_team_run(TEAM_ID, run_id, session_id, timeout=1800)
    run.raise_for_status()
    print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
