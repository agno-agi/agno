"""
Decide Which Thread Follow-ups Need a Reply
===========================================

In a thread the bot follows, a decision model reads each untagged reply before the
agent runs. When it is confident no reply is needed (thanks, a reaction, people
talking to each other) the agent does not run at all. In every other case, and
whenever the decision model fails, the agent runs as usual and can still call
skip_reply itself.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY, and
`pip install "agno[openai-decisions]"`
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/thread_followups_decision_model.py
Try in Slack: Mention the bot with "My project is Cedar". In that thread, without a
mention, reply "thanks!" (no answer, and no agent run), then "What is my project?"
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history, channels:history, and the
message.channels event (groups:history and message.groups for private channels)
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIDecisions, OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.slack import Slack

# ---------------------------------------------------------------------------
# Create Slack AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="slack-thread-decisions-db",
    db_file="tmp/slack_thread_decisions.db",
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
    id="slack-thread-decisions-os",
    description="AgentOS serving a Slack assistant that asks a decision model which follow-ups need a reply.",
    agents=[assistant],
    interfaces=[
        Slack(
            agent=assistant,
            reply_to_mentions_only=True,
            reply_to_thread_after_mention=True,
            reply_decision_model=OpenAIDecisions(id="gpt-6-luna"),
            # How sure the decision model must be that no reply is needed before the agent is not run
            reply_decision_threshold=0.9,
        )
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run Slack AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
