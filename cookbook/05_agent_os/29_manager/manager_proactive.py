"""Super Agent posts to Slack what needs the company's attention, without being asked.

On a schedule, AgentOS asks Super Agent what needs attention: proposed Tasks and Projects, Tasks in
review and failed Tasks. Each check is a conversation of its own, and in it Super Agent can only read.
When it answers NOTHING, nothing is posted. Any other answer is posted to the channel through the Slack
interface that serves Super Agent. Later checks are shown what was already posted, so they stay quiet
until something is new.

A person who replies in the thread and mentions the bot talks to Super Agent about that message.

Proactive checks need the scheduler, Company, a channel and a Slack interface with
team=agent_os.manager. Without one of them, or with an empty channel, AgentOS still starts, and says
once in its log what the checks wait for.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY. Invite the bot to the channel.
Run: .venvs/demo/bin/python cookbook/05_agent_os/29_manager/manager_proactive.py
Try: start a check now instead of waiting for the hour:
    curl -X POST localhost:7777/schedules/agno-super-agent-proactive/trigger
The channel gets one message about the proposed Task this example adds. Start a second check: its
answer is NOTHING and the channel gets no message.
Slack scopes: app_mentions:read, assistant:write, channels:history, chat:write, im:history, users:read
"""

import os
import time
from pathlib import Path

from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, CompanyConfig, OSManager, Proactive
from agno.os.interfaces.slack import Slack

PORT = 7777
# A public channel by name, or any channel by its ID. A private channel needs its ID.
CHANNEL = os.getenv("PROACTIVE_CHANNEL", "#agentos")
Path("tmp").mkdir(exist_ok=True)
db = SqliteDb(db_file=f"tmp/manager_proactive_{int(time.time())}.db")
model = OpenAIResponses(id="gpt-5.6-luna")

agent_os = AgentOS(
    name="Proactive Super Agent demo",
    db=db,
    manager=OSManager(
        model=model,
        access_docs=False,
        proactive=Proactive(
            # Every hour from 9 to 18, Monday to Friday
            cron="0 9-18 * * 1-5",
            timezone="Europe/London",
            channel=CHANNEL,
            # Optional: what this company wants from a check, in its own words
            instructions="Lead with failed Tasks.",
        ),
    ),
    company=CompanyConfig(model=model),
    scheduler=True,
    telemetry=False,
)
# The manager exists only once AgentOS is constructed.
agent_os.interfaces.append(Slack(team=agent_os.manager))
app = agent_os.get_app()


def add_a_proposed_task() -> None:
    """One Task that waits for a person, so the first check has something to say."""
    company = CompanyManager(db)
    goal = company.create(
        name="AgentOS maintenance",
        objective="Keep this AgentOS up to date with its upstream template.",
    )
    company.create_task(
        title="Upgrade to Agno 3.3.1",
        goal_id=goal["id"],
        brief="The upstream template pins a newer Agno. List the changes and open a pull request.",
    )


if __name__ == "__main__":
    add_a_proposed_task()
    print(f"Super Agent posts to {CHANNEL}. To start a check now:")
    print(
        f"  curl -X POST localhost:{PORT}/schedules/agno-super-agent-proactive/trigger"
    )
    agent_os.serve(app=app, port=PORT)
