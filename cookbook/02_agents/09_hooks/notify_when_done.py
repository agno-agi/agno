"""
Notify When Done
=============================

Get a message when a run ends, so you do not have to watch it.

`notify` runs when a run has ended and is stored, and says how it ended. Unlike a
post-hook, it also runs when the agent fails or pauses for approval. A failed run posts no
detail to Slack: its error can hold credentials. Look the run up by the IDs in the message.

Prerequisites: OPENAI_API_KEY, SLACK_TOKEN (a bot token with the chat:write scope) and
SLACK_CHANNEL (a channel the bot is in)
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.notifiers.slack import SlackNotifier
from agno.run.agent import RunOutput

# ---------------------------------------------------------------------------
# Create Notifiers
# ---------------------------------------------------------------------------
# Pass on=["error", "paused"] to hear only about runs that need you
slack = SlackNotifier(channel=getenv("SLACK_CHANNEL", "#agent-runs"))


def log_outcome(run_output: RunOutput, agent: Agent) -> None:
    """Any function works too. Name the arguments you want, such as run_output, agent or user_id."""
    print(f"{agent.name}: run {run_output.run_id} ended as {run_output.status.value}")


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
agent = Agent(
    name="Research Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=SqliteDb(db_file="tmp/agents.db"),
    instructions="Answer in three short bullet points.",
    notify=[slack, log_outcome],
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response("What makes a good incident postmortem?", stream=True)
