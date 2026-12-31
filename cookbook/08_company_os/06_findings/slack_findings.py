"""Let Super Agent share a pilot Finding in a dedicated Slack channel."""

from os import getenv
from pathlib import Path
from uuid import uuid4

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.goals import Goal, GoalsConfig, Routine, Source
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from fastapi import FastAPI


def app(port: int = 7777) -> FastAPI:
    if not getenv("AGENTOS_PROACTIVE_CHANNEL", "").strip():
        raise ValueError(
            "Set AGENTOS_PROACTIVE_CHANNEL to a test channel before posting Findings."
        )

    from agno.os.interfaces.slack import Slack

    # Use the sample updates unless the reader selects Slack channels as input.
    channels = getenv("PILOT_CHANNELS", "").split()
    updates = Path(__file__).resolve().parent
    sources = [
        Source(type="slack", reference=channel, config={"lookback_hours": 1})
        for channel in channels
    ] or [
        Source(type="markdown", reference=str(updates / "sales.md")),
        Source(type="markdown", reference=str(updates / "engineering.md")),
    ]

    pilots = Goal(
        id="pilots",
        name="Customer pilots",
        sources=sources,
        routines=[
            Routine(
                name="review-pilot",
                skills=["scan-sources", "report-finding"],
                instructions="""\
Consider only the Northstar pilot exercise.
Look for a way one team can unblock another. Cite the relevant updates.
Report a new Finding only if the Goal history lacks the discovery.
Explain what you would still need to ask Northstar.
""",
            )
        ],
    )

    model = OpenAIResponses(id="gpt-6.1-terra")
    agent_os = AgentOS(
        telemetry=False,
        # Keep previous Findings out of a new channel when switching demos.
        db=SqliteDb(db_file=f"tmp/slack-pilot-{uuid4().hex}.db"),
        goals=GoalsConfig(model=model, goals=[pilots]),
        manager=OSManager(model=model, access_docs=False, proactive=True),
        scheduler=True,
        scheduler_base_url=f"http://127.0.0.1:{port}",
    )
    agent_os.interfaces.append(Slack(team=agent_os.manager))
    return agent_os.get_app()


if __name__ == "__main__":
    port = int(getenv("AGENT_OS_PORT", "7777"))
    uvicorn.run(app(port=port), host="127.0.0.1", port=port)
