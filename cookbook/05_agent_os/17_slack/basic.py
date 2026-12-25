"""
Serve an Agent in Slack
=======================

Mount one persistent Agent on the Slack interface. Try a direct message, then
mention the bot in a channel. It ignores ordinary channel messages.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/basic.py
Try in Slack: Say "My project is Cedar." In the same thread, ask for the project name.
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.slack import Slack

db = SqliteDb(
    id="slack-basic-db",
    db_file="tmp/slack_basic.db",
)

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

agent_os = AgentOS(
    id="slack-basic-os",
    description="AgentOS serving one persistent Slack assistant.",
    agents=[assistant],
    interfaces=[
        Slack(
            agent=assistant,
            reply_to_mentions_only=True,
        )
    ],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
