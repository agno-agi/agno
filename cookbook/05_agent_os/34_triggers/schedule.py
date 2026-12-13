"""
Schedule Triggers
=================

A trigger's event can be a time. A Schedule trigger starts a run of its target on a cron
expression, read in a timezone:

    Trigger(
        name="daily-digest",
        on=Schedule("0 9 * * 1-5", timezone="Europe/London"),
        agent=digest,
        input="Write today's digest.",
    )

Declaring one turns the AgentOS scheduler on. The trigger is stored as a schedule of its name,
so it shows with the other schedules, and each run is a new session. Remove the trigger from
the code and the schedule is turned off at the next start.

Run (set DIGEST_CRON="* * * * *" to see a run every minute):
    export OPENAI_API_KEY=...
    .venvs/demo/bin/python cookbook/05_agent_os/34_triggers/schedule.py
"""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.triggers import Schedule, Trigger

# ---------------------------------------------------------------------------
# Create the agent
# ---------------------------------------------------------------------------
db = SqliteDb(db_file="tmp/triggers.db")

digest = Agent(
    id="digest-writer",
    name="Digest Writer",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    instructions=[
        "Write a short digest: three things an engineering team should check today."
    ],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Create the trigger
# ---------------------------------------------------------------------------
daily_digest = Trigger(
    name="daily-digest",
    on=Schedule(getenv("DIGEST_CRON", "0 9 * * 1-5"), timezone="Europe/London"),
    agent=digest,
    input="Write today's digest.",
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------
agent_os = AgentOS(
    id="schedule-triggers",
    description="A schedule starts Digest Writer",
    agents=[digest],
    db=db,
    triggers=[daily_digest],
    telemetry=False,
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent_os.serve(app="schedule:app", port=7777, reload=False)
