"""Submit a team run and retrieve it from another client.

Start _server.py without OS_SECURITY_KEY.
Run: .venvs/demo/bin/python cookbook/05_agent_os/03_python_client/08_background_team.py
"""

import asyncio

from agno.client import AgentOSClient

BASE_URL = "http://localhost:7778"
TEAM_ID = "research-team"


async def main() -> None:
    client = AgentOSClient(base_url=BASE_URL)
    ticket = await client.run_team(
        TEAM_ID, "Suggest three topics for an agent tutorial.", background=True
    )
    assert ticket.run_id and ticket.session_id
    print(ticket.run_id, ticket.session_id)

    # A separate process can use the same IDs and credentials.
    reader = AgentOSClient(base_url=BASE_URL)
    current = await reader.get_team_run(TEAM_ID, ticket.run_id, ticket.session_id)
    print(current.status)
    run = await reader.wait_for_team_run(
        TEAM_ID, ticket.run_id, ticket.session_id, timeout=1800
    )
    run.raise_for_status()
    print(run.content)


if __name__ == "__main__":
    asyncio.run(main())
