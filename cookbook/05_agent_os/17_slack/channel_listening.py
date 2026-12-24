"""
Answer Only Useful Channel Messages in Slack
============================================

Mount one persistent Agent on the Slack interface. It sees every channel message.
A message that mentions it is always answered. For any other channel message the
agent answers a question or request it can help with, or calls skip_reply to stay
silent on chatter. relevant_instructions replaces the default rule for that choice.
Both choices use the normal agent run.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/channel_listening.py
Try in Slack: Without a mention, post "lunch at 1?" (no reply),
"when is payroll this month?" (no reply), then
"is anyone around who knows how to rebase onto main?" (answered)
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history, channels:history, and the
message.channels event (groups:history and message.groups for private channels)
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.slack import Slack

# ---------------------------------------------------------------------------
# Create Slack AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="slack-channel-listening-db",
    db_file="tmp/slack_channel_listening.db",
)

assistant = Agent(
    id="slack-channel-assistant",
    name="Slack Channel Assistant",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    instructions=[
        "You are a helpful assistant in a team Slack channel.",
        "Keep answers concise and easy to scan.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
    markdown=True,
)

agent_os = AgentOS(
    id="slack-channel-listening-os",
    description="AgentOS serving a Slack assistant that answers only useful channel messages.",
    agents=[assistant],
    interfaces=[
        Slack(
            agent=assistant,
            reply_to_mentions_only=False,
            reply_to_relevant_only=True,
            relevant_instructions="Answer engineering questions only; leave HR and payroll questions to people.",
        )
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run Slack AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
