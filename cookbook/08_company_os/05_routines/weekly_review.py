"""Schedule a Monday review that stays paused until you enable it."""

from os import getenv
from pathlib import Path

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.goals import Goal, GoalsConfig, Routine, Source
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from fastapi import FastAPI

notes = Path(__file__).with_name("release_notes.md").resolve()

weekly_review = Routine(
    name="weekly-review",
    cron="0 9 * * 1",
    timezone="Europe/London",
    enabled=False,
    auto_accept=False,
    skills=["scan-sources", "propose-task"],
    instructions="""\
Compare release notes with the installation guide requirements.
Check existing projects and tasks before proposing a change.
For a new gap, propose one backlog task and cite the release notes.
Summarize what changed and which decisions still need a human.
""",
)

documentation = Goal(
    id="documentation",
    name="Documentation",
    objective="Keep the installation guide current.",
    sources=[Source(type="markdown", reference=str(notes))],
    routines=[weekly_review],
)


def app(port: int = 7777) -> FastAPI:
    # With no executor selected, the Routine uses Mini Agent.
    agent_os = AgentOS(
        telemetry=False,
        db=SqliteDb(db_file="tmp/weekly-review.db"),
        goals=GoalsConfig(
            model=OpenAIResponses(id="gpt-6.1-terra"), goals=[documentation]
        ),
        scheduler=True,
        scheduler_base_url=f"http://127.0.0.1:{port}",
    )
    return agent_os.get_app()


if __name__ == "__main__":
    port = int(getenv("AGENT_OS_PORT", "7777"))
    uvicorn.run(app(port=port), host="127.0.0.1", port=port)
