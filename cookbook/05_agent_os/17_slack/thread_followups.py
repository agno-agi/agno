"""
Answer Thread Follow-ups in Slack
=================================

Mount one persistent Agent on the Slack interface. In channels it answers a message
that mentions it. For untagged replies in that thread, a separate model call reads
the opening message and recent replies to decide whether someone needs an answer.
Set reply_to_thread_after_mention=True to answer every follow-up.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/thread_followups.py
Try in Slack: Mention the bot with "My project is Cedar", then reply in that thread
without a mention: "What is my project?"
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
    id="slack-thread-followups-db",
    db_file="tmp/slack_thread_followups.db",
)

assistant = Agent(
    id="slack-thread-assistant",
    name="Slack Thread Assistant",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    instructions=[
        "You are a helpful assistant in Slack.",
        "Keep answers concise and easy to scan.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
    markdown=True,
)

agent_os = AgentOS(
    id="slack-thread-followups-os",
    description="AgentOS serving a Slack assistant that follows a thread after a mention.",
    agents=[assistant],
    interfaces=[
        Slack(
            agent=assistant,
            reply_to_mentions_only=True,
            reply_to_thread_after_mention="auto",
        )
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run Slack AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
