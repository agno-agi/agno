"""Remember a project across replies in the same Slack thread."""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack

    for name in ("SLACK_TOKEN", "SLACK_SIGNING_SECRET"):
        if not getenv(name, "").strip():
            raise ValueError(f"Set {name} before starting the Slack server.")

    db = SqliteDb(id="slack-basic-db", db_file="tmp/slack_basic.db")
    assistant = Agent(
        id="slack-assistant",
        name="Slack Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
        Answer questions in the current Slack thread.
        Keep answers concise and easy to scan.
        """,
        add_history_to_context=True,
        num_history_runs=3,
    )
    return AgentOS(
        id="slack-basic-os",
        description="AgentOS serving one persistent Slack assistant.",
        agents=[assistant],
        interfaces=[Slack(agent=assistant, reply_to_mentions_only=True)],
        telemetry=False,
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
