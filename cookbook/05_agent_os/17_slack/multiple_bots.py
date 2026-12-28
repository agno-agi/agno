"""
Mount Multiple Slack Bots
=========================

Serve a research bot and an analysis bot from one AgentOS. Each Slack app has
its own token, signing secret, URL prefix and thread sessions.

Prerequisites: RESEARCH_SLACK_TOKEN, RESEARCH_SLACK_SIGNING_SECRET, ANALYST_SLACK_TOKEN, ANALYST_SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/multiple_bots.py
Try in Slack: Ask the research bot for sources, then ask the analyst bot for a brief
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history (per app)
"""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def required_env(name: str) -> str:
    value = getenv(name)
    if not value:
        raise ValueError(f"{name} is required for this example")
    return value


def app() -> FastAPI:
    research_token = required_env("RESEARCH_SLACK_TOKEN")
    research_secret = required_env("RESEARCH_SLACK_SIGNING_SECRET")
    analyst_token = required_env("ANALYST_SLACK_TOKEN")
    analyst_secret = required_env("ANALYST_SLACK_SIGNING_SECRET")

    if research_token == analyst_token or research_secret == analyst_secret:
        raise ValueError(
            "Use a separate bot token and signing secret for each Slack app."
        )

    from agno.os.interfaces.slack import Slack
    from agno.tools.websearch import WebSearchTools

    db = SqliteDb(
        id="slack-multiple-bots-db",
        db_file="tmp/slack_multiple_bots.db",
    )

    researcher = Agent(
        id="slack-research-bot",
        name="Slack Research Bot",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[WebSearchTools()],
        instructions="""\
Research current questions and cite source links.
Introduce yourself as the Research Bot.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    analyst = Agent(
        id="slack-analysis-bot",
        name="Slack Analysis Bot",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Turn information from the user into concise findings and next steps.
Introduce yourself as the Analysis Bot.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="slack-multiple-bots-os",
        description="AgentOS serving two separately credentialed Slack apps.",
        agents=[researcher, analyst],
        interfaces=[
            Slack(
                agent=researcher,
                prefix="/research",
                token=research_token,
                signing_secret=research_secret,
                streaming=True,
            ),
            Slack(
                agent=analyst,
                prefix="/analyst",
                token=analyst_token,
                signing_secret=analyst_secret,
                streaming=True,
            ),
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
