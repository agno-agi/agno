"""Super Agent posts the company's waiting decisions in Slack, without being asked.

With OSManager(proactive=True), AgentOS looks every 15 minutes at what waits on a person under every
active Goal: proposed Tasks and Projects, Tasks in review, failed Tasks and Tasks whose run asked a
question. Items it has not considered go together to one model run with no tools, which raises at
most one decision that would move work forward today. AgentOS posts it to the channel
with the one reply that acts on it, and keeps a receipt: a decision is asked once, however long it
waits. When nothing is new, no model runs.

To start the proposed Task, reply to the post and tag the bot, e.g. "@Super Agent start it".
If you enable Slack(reply_to_thread_after_mention=True) and subscribe to message events for the
channel, "start it" works on the first reply too, since Super Agent wrote the opening post.

The channel comes from AGENTOS_PROACTIVE_CHANNEL: a channel name or ID the bot is a member of.
Proactive(channel="#platform", cron="0 9 * * 1-5", timezone="Europe/London") names the channel
and the schedule in code. The channel is the audience: everyone in it reads the decisions posted
there, whether or not they can see those Tasks in AgentOS. Proactive posts need the scheduler,
Company, a channel and one Slack interface with team=agent_os.manager. Without one of them AgentOS
still starts, and says in its log what is missing.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY, AGENTOS_PROACTIVE_CHANNEL.
Run: .venvs/demo/bin/python cookbook/05_agent_os/29_manager/manager_proactive.py
Try: start a check now instead of waiting for the quarter hour:
    curl -X POST localhost:7777/schedules/agno-super-agent-proactive/trigger
The channel gets one post about the proposed Task this example adds. Start a second check: no
model runs and the channel gets no post.
Slack scopes: app_mentions:read, assistant:write, channels:history, channels:read, chat:write,
im:history, users:read
"""

import time
from pathlib import Path

from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.os.interfaces.slack import Slack

PORT = 7777
Path("tmp").mkdir(exist_ok=True)
db = SqliteDb(db_file=f"tmp/manager_proactive_{int(time.time())}.db")
model = OpenAIResponses(id="gpt-5.6-luna")

agent_os = AgentOS(
    name="Proactive Super Agent demo",
    db=db,
    # The channel is read from AGENTOS_PROACTIVE_CHANNEL.
    manager=OSManager(model=model, access_docs=False, proactive=True),
    company=CompanyConfig(model=model),
    scheduler=True,
    telemetry=False,
)
# The manager exists only once AgentOS is constructed.
agent_os.interfaces.append(Slack(team=agent_os.manager))
app = agent_os.get_app()


def add_a_proposed_task() -> None:
    """One Task that waits for a person, so the first check has something to post."""
    company = CompanyManager(db)
    goal = company.create(
        name="AgentOS maintenance",
        objective="Keep this AgentOS up to date with its upstream template.",
    )
    company.create_task(
        title="Upgrade to Agno 3.3.2",
        goal_id=goal["id"],
        brief=(
            "The upstream template now pins agno 3.3.2 and this AgentOS runs 3.3.1. "
            "List the changes and open a pull request."
        ),
    )


if __name__ == "__main__":
    add_a_proposed_task()
    print("To start a proactive check now:")
    print(
        f"  curl -X POST localhost:{PORT}/schedules/agno-super-agent-proactive/trigger"
    )
    agent_os.serve(app=app, port=PORT)
