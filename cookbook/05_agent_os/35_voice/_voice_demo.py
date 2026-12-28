"""Shared local server setup for the voice cookbooks."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Union

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team


def demo_db(name: str) -> SqliteDb:
    Path("tmp").mkdir(exist_ok=True)
    return SqliteDb(db_file=f"tmp/{name}.db")


def current_time() -> str:
    """Get the current time in UTC."""
    return datetime.now(timezone.utc).strftime("%H:%M UTC")


def serve(os: AgentOS, target: Union[Agent, Team], *, mode: str) -> None:
    parser = argparse.ArgumentParser(description="Run a local AgentOS voice example.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check configuration without starting the server.",
    )
    args = parser.parse_args()
    app = os.get_app()
    if not args.check:
        os.serve(app=app)
        return

    if os.manager:
        assert os.manager is target and os._company_db is not None
        assert all(team.voice is None for team in os.teams if team is not target)
    elif isinstance(target, Team):
        assert all(member.voice is None for member in target.members)
    else:
        assert os.agents == [target]
    actual = target.voice.mode if target.voice else "off"
    assert actual == mode, (actual, mode)
    if mode != "off":
        import aiortc
        import webrtcvad

        route = (
            "/teams/{team_id}/voice"
            if isinstance(target, Team)
            else "/agents/{agent_id}/voice"
        )
        assert route in app.openapi()["paths"]
        print(
            f"{route} configured with aiortc {aiortc.__version__} and VAD {webrtcvad.__version__}"
        )
    print(f"{target.name} voice mode: {actual}")
