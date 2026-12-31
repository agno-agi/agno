"""
Let One Slack App Address Another
=================================

Use two Slack apps in one workspace for one-way delegation. The coordinator
ignores bot messages; only the researcher opts in with respond_to_other_apps.

Prerequisites: COORDINATOR_SLACK_TOKEN, COORDINATOR_SLACK_SIGNING_SECRET, RESEARCHER_SLACK_TOKEN, RESEARCHER_SLACK_SIGNING_SECRET, RESEARCHER_SLACK_USER_ID, OPENAI_API_KEY
RESEARCHER_SLACK_USER_ID is the researcher bot user's Slack member ID (profile > Copy member ID).
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/peer_agents.py
Try in Slack: Ask the coordinator to delegate a comparison of pip and uv
See README.md for scopes and Slack event subscriptions for both apps.
"""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.run import RunContext
from fastapi import FastAPI


def required_env(name: str) -> str:
    value = getenv(name)
    if not value:
        raise ValueError(f"{name} is required for this example")
    return value


def app() -> FastAPI:
    coordinator_token = required_env("COORDINATOR_SLACK_TOKEN")
    coordinator_secret = required_env("COORDINATOR_SLACK_SIGNING_SECRET")
    researcher_token = required_env("RESEARCHER_SLACK_TOKEN")
    researcher_secret = required_env("RESEARCHER_SLACK_SIGNING_SECRET")
    researcher_user_id = required_env("RESEARCHER_SLACK_USER_ID")

    if coordinator_token == researcher_token or coordinator_secret == researcher_secret:
        raise ValueError(
            "Use a separate bot token and signing secret for each Slack app."
        )

    from agno.os.interfaces.slack import Slack
    from agno.tools.slack import SlackTools
    from agno.tools.websearch import WebSearchTools

    db = SqliteDb(
        id="slack-peer-agents-db",
        db_file="tmp/slack_peer_agents.db",
    )

    slack = SlackTools(token=coordinator_token, include_tools=["send_message_thread"])

    def ask_researcher(run_context: RunContext, question: str) -> str:
        """Ask the researcher in the Slack thread that started this run."""
        context = run_context.dependencies or {}
        channel = context.get("Slack channel_id")
        thread = context.get("Slack thread_ts")
        if not channel or not thread:
            return "Ask from a Slack thread shared by both apps."

        return slack.send_message_thread(
            channel=channel,
            thread_ts=thread,
            text=f"<@{researcher_user_id}> {question}",
        )

    coordinator = Agent(
        id="slack-peer-coordinator",
        name="Slack Peer Coordinator",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[ask_researcher],
        instructions="""Answer ordinary project questions directly.
When someone asks you to delegate research, call ask_researcher once.
Include a self-contained question without Slack mentions.""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    researcher = Agent(
        id="slack-peer-researcher",
        name="Slack Peer Researcher",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[WebSearchTools()],
        instructions="""You are the research specialist for another Slack app.
When the coordinator mentions you, research the request and cite sources.
Reply in the same thread without mentioning the coordinator again.""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="slack-peer-agents-os",
        description="AgentOS serving an asymmetric pair of peer Slack apps.",
        agents=[coordinator, researcher],
        interfaces=[
            Slack(
                agent=coordinator,
                prefix="/coordinator",
                token=coordinator_token,
                signing_secret=coordinator_secret,
                respond_to_other_apps=False,
            ),
            Slack(
                agent=researcher,
                prefix="/researcher",
                token=researcher_token,
                signing_secret=researcher_secret,
                respond_to_other_apps=True,
            ),
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
