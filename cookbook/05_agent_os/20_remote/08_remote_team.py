"""Stream only the coordinator’s answer while the team delegates to members."""

import asyncio
from argparse import ArgumentParser
from os import getenv
from uuid import uuid4

from agno.client import AgentOSClient
from agno.run.team import RunCompletedEvent, RunContentEvent, RunErrorEvent
from agno.team import RemoteTeam


async def main(auth: bool) -> None:
    key = getenv("OS_SECURITY_KEY") if auth else None
    if auth and not key:
        raise SystemExit(
            "Set OS_SECURITY_KEY to the private demo key used by the server."
        )
    url = "http://127.0.0.1:7780"
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    config = await AgentOSClient(base_url=url, headers=headers).aget_team(
        "research-team"
    )
    print("Connected to", config.name)

    team = RemoteTeam(base_url=url, team_id="research-team")
    user_id = f"reader-{uuid4()}"
    response = await team.arun(
        "Ask the researcher to explain CSV in two sentences.",
        user_id=user_id,
        auth_token=key,
    )
    response.raise_for_status()
    if not response.session_id:
        raise RuntimeError("The team returned no session ID.")
    print("Team session", response.session_id)
    print(response.content)

    saw_text = False
    async for event in team.arun(
        "Ask the researcher to compare CSV and JSON for nested records.",
        session_id=response.session_id,
        user_id=user_id,
        stream=True,
        stream_events=True,
        auth_token=key,
    ):
        # Member events use different classes, even when they contain text.
        if isinstance(event, RunContentEvent) and event.content:
            saw_text = True
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "Remote team failed.")
        elif isinstance(event, RunCompletedEvent):
            if not saw_text and event.content:
                print(event.content, end="")
            print("\nTeam run", event.run_id)
            return
    raise RuntimeError("The team stream ended without completion.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--auth", action="store_true", help="Use OS_SECURITY_KEY.")
    asyncio.run(main(parser.parse_args().auth))
