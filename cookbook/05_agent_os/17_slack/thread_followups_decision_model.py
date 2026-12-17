"""
Decide Which Thread Follow-ups Super Agent Answers
==================================================

Serve Super Agent through Slack. In a thread it follows, a decision model reads
each untagged reply before Super Agent runs. When it is confident no reply is
needed (thanks, a reaction, people talking to each other) Super Agent does not
run at all. In every other case, and whenever the decision model fails, Super
Agent runs as usual and can still stay silent itself.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY, and
`pip install "agno[openai-decisions]"`
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/thread_followups_decision_model.py
Try in Slack: Mention the bot with "My project is Cedar". In that thread, without a
mention, reply "thanks!" (no answer, and no run), then "What is my project?"
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history, channels:history, and the
message.channels event (groups:history and message.groups for private channels)
"""

from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIDecisions, OpenAIResponses
from agno.os import AgentOS, OSManager
from agno.os.interfaces.slack import Slack

# ---------------------------------------------------------------------------
# Create Super Agent Slack AgentOS
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="slack-thread-decisions-db",
    db_file="tmp/slack_thread_decisions.db",
)

agent_os = AgentOS(
    id="slack-thread-decisions-os",
    description="AgentOS whose Super Agent asks a decision model which Slack follow-ups need a reply.",
    db=db,
    manager=OSManager(
        model=OpenAIResponses(id="gpt-5.6-luna"),
        access_docs=False,
        reply_decision_model=OpenAIDecisions(id="gpt-6-luna"),
        # How sure the decision model must be that no reply is needed before Super Agent is not run
        reply_decision_threshold=0.9,
    ),
)
# The manager exists only once AgentOS is constructed.
agent_os.interfaces.append(
    Slack(team=agent_os.manager, reply_to_thread_after_mention=True)
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run Slack AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
