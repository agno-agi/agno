"""A Slack channel as a Goal Source: a Routine reads the threads started lately and proposes Tasks that link to them.

    Source(type="slack", reference="#bugs", config={"lookback_hours": 24})

1. Name the channel on the Goal's Source.
2. Invite the Slack bot to the channel. A channel the bot is a member of can be a Source; one
   it is not in cannot be read. What people write there reaches Task titles and briefs on the
   Company board.
3. The Routine runs on Mini Agent. It lists the threads started in the last lookback_hours,
   each with the start of its first message, and reads the ones that may hold work: one
   document per thread with the replies it has. A reply to a thread that
   started before that window is not seen, however often the Routine runs. The bot's own
   messages and the threads it started are left out.
4. For a thread that reports something to fix, it proposes a Task. The Task's evidence link
   is the thread's permalink, so it opens the message in Slack.
5. The Task waits in Backlog for a person. On a Goal that reads a Slack channel, a Routine's
   auto-accept takes a proposal only when the policy's source_ids names every Slack channel
   and GitHub Source of the Goal.
6. The next scan proposes nothing new for the same thread: one thread is one Task.

The channel is read with the token of the Slack interface on AgentOS. The same setup works
from chat: "Monitor this channel" in the channel itself, or "Monitor #bugs" anywhere else.
Super Agent asks how often to check when you have not said, and creates the Goal, its Source
and a Routine. When the bot is not in the channel it says: "Invite me to #bugs, then ask me again."

Slack scopes: channels:history and channels:read for a public channel, groups:history and
groups:read for a private one. agno/os/interfaces/slack/manifest.json lists all four.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY and PostgreSQL
(./cookbook/scripts/run_pgvector.sh). The read uses only the bot token. The signing secret is
what the Slack interface needs to accept events from Slack; this example receives none.

Try it: post "the export button returns a 500 on large files" in the channel, then run

    SLACK_CHANNEL="#bugs" .venvs/demo/bin/python cookbook/05_agent_os/30_company/22_slack_channel_source.py

It serves AgentOS on a free local port, because the scheduler starts a Routine over HTTP.
The server checks no permissions, so keep it local.
"""

import os
import socket
import threading
import time
from typing import Any, Dict, List
from uuid import uuid4

import httpx
import uvicorn
from agno.company import Goal, Routine, Source
from agno.db.postgres import PostgresDb
from agno.job_queue import QueueConfig
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, CompanyConfig, OSManager
from agno.os.interfaces.slack import Slack

CHANNEL = os.getenv("SLACK_CHANNEL", "#bugs")
OS_ID = "company-slack-source"

with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    PORT = probe.getsockname()[1]
BASE_URL = f"http://127.0.0.1:{PORT}"

db = PostgresDb(
    db_url=os.getenv("COMPANY_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
    db_schema="company_slack_source_" + uuid4().hex[:8],
)
model = OpenAIResponses(id="gpt-5.6-luna")

INSTRUCTIONS = (
    "Use the intake skill. List the threads of the Goal's Slack Source and read the ones that may "
    "report something broken; a thread that is plainly chatter needs no read. For each thread in which "
    "someone reports something broken, propose one Task with intake_goal_source, with the thread's "
    "link as its evidence and the thread's path as its proposal_key. Skip jokes, questions and "
    "complaints with nothing to fix. Put the Tasks in a Project named 'Reported bugs': reuse it when "
    "it exists, propose it when it does not. Leave the executor empty. In the brief, quote the report "
    "and say who reported it."
)

# ---------------------------------------------------------------------------
# The Goal, its Slack Source and its Routine, declared in code
# ---------------------------------------------------------------------------
goals = [
    Goal(
        id="product-quality",
        name="Product quality",
        sources=[
            Source(type="slack", reference=CHANNEL, config={"lookback_hours": 24})
        ],
        routines=[Routine(name="slack-intake", instructions=INSTRUCTIONS)],
    ),
]

agent_os = AgentOS(
    id=OS_ID,
    db=db,
    company=CompanyConfig(model=model, goals=goals),
    manager=OSManager(model=model, access_docs=False),
    queue=QueueConfig(durable=True, db=db, poll_interval=0.5),
    scheduler=True,
    scheduler_poll_interval=1,
    scheduler_base_url=BASE_URL,
    telemetry=False,
)
# The Slack Source reads with this interface's token. The manager exists once AgentOS is constructed.
agent_os.interfaces.append(Slack(team=agent_os.manager))
app = agent_os.get_app()


def tasks(client: httpx.Client) -> List[Dict[str, Any]]:
    """Every Task of the Goal, from all pages of the list."""
    found: List[Dict[str, Any]] = []
    page = 1
    while True:
        params = {"goal_id": "product-quality", "limit": 100, "page": page}
        listed = client.get("/company/tasks", params=params).json()
        found.extend(listed["data"])
        if not listed["data"] or page >= listed["meta"]["total_pages"]:
            return found
        page += 1


def wait_until_healthy() -> None:
    for _ in range(60):
        try:
            if httpx.get(BASE_URL + "/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise RuntimeError("AgentOS did not start")


def scan(client: httpx.Client, routine_id: str, seconds: int = 300) -> Dict[str, Any]:
    """Start the Routine, wait for its run to end, and return the run."""
    path = f"/company/routines/{routine_id}/runs"
    before = len(client.get(path).json()["data"])
    client.post(f"/company/routines/{routine_id}/trigger").raise_for_status()
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        runs = client.get(path).json()["data"]
        if len(runs) > before and runs[0]["status"] not in (
            "running",
            "pending",
            "queued",
        ):
            return runs[0]
        time.sleep(3)
    raise TimeoutError("The Routine run did not end in time")


def main(client: httpx.Client) -> None:
    routine = client.get(
        "/company/routines", params={"goal_id": "product-quality"}
    ).json()["data"][0]
    print(f"Routine '{routine['name']}' reads {CHANNEL}, the last 24 hours.")

    run = scan(client, routine["id"])
    print(f"Routine run ended: {run['status']}")
    # A channel that cannot be read fails the run and says why. An empty channel does not.
    assert run["status"] == "success", run.get("error")

    proposed = tasks(client)
    if not proposed:
        print(
            "No Task proposed. Post a bug report in the channel, as a person, and run again."
        )
        return
    for task in proposed:
        task = client.get(f"/company/tasks/{task['id']}").json()
        print(f"\nTask '{task['title']}' is {task['status']}")
        print(f"  Brief: {task['brief'][:300]}")
        for item in task["evidence"]:
            print(f"  Evidence: {item['link']}")
        assert task["status"] == "backlog", "a proposal from Slack waits for a person"
        assert all("/archives/" in item["link"] for item in task["evidence"])

    again = scan(client, routine["id"])
    after = tasks(client)
    print(
        f"\nSecond scan ended: {again['status']}. Tasks before: {len(proposed)}, after: {len(after)}"
    )
    # The second scan has to finish too: a board that did not change after a failed scan proves nothing.
    assert again["status"] == "success", again.get("error")
    # A new post between the scans may add a Task; no thread gets a second one.
    threads = [item["link"] for task in after for item in task["evidence"]]
    assert len(threads) == len(set(threads)), "one thread is one Task"


if __name__ == "__main__":
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
    )
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        wait_until_healthy()
        with httpx.Client(base_url=BASE_URL, timeout=180) as client:
            main(client)
    finally:
        # Let the server finish its shutdown before the interpreter exits.
        server.should_exit = True
        thread.join()
