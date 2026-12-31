"""
Answer Thread Follow-ups in Slack
=================================

Mount one persistent Agent on the Slack interface. In channels it answers a message
that mentions it. In that thread the agent can answer an untagged follow-up
or call skip_reply to stay silent. Both choices use the normal agent run.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/thread_followups.py
Try in Slack: Mention the bot with "My project is Cedar", then reply in that thread
without a mention: "What is my project?"
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history, channels:history, and the
message.channels event (groups:history and message.groups for private channels)
"""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack

    db = SqliteDb(
        id="slack-thread-followups-db",
        db_file="tmp/slack_thread_followups.db",
    )

    assistant = Agent(
        id="slack-thread-assistant",
        name="Slack Thread Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Answer questions in the current Slack thread.
Keep answers concise and easy to scan.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="slack-thread-followups-os",
        description="AgentOS serving a Slack assistant that follows a thread after a mention.",
        agents=[assistant],
        interfaces=[
            Slack(
                agent=assistant,
                reply_to_mentions_only=True,
                reply_to_thread_after_mention=True,
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
