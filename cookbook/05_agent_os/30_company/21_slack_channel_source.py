"""A Slack channel as a Goal Source: a Routine reads its recent threads and proposes Tasks that link to them.

    Source(type="slack", reference="#bugs", config={"lookback_hours": 24})

1. Invite the Slack bot to the channel. A channel the bot is not in cannot be read.
2. The Routine runs on Mini Agent. It lists the channel's recent threads, one document per
   thread, and reads them. The bot's own messages and the threads it started are left out.
3. For a thread that reports something to fix, it proposes a Task. The Task's evidence link
   is the thread's permalink, so it opens the message in Slack.
4. The Task waits in Backlog for a person. A proposal from a Slack channel is never accepted
   by a Routine's auto-accept, unless the policy's source_ids names the Source.

The channel is read with the token of the Slack interface on AgentOS. A person can also add
the Source in chat: "Add #bugs as a Source of the Product quality Goal."

Slack scopes: channels:history and channels:read for a public channel, groups:history and
groups:read for a private one. agno/os/interfaces/slack/manifest.json lists all four.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY and PostgreSQL
(./cookbook/scripts/run_pgvector.sh).

Try it: post "the export button returns a 500 on large files" in the channel, then run

    SLACK_CHANNEL="#bugs" .venvs/demo/bin/python cookbook/05_agent_os/30_company/21_slack_channel_source.py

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
    "Use the intake skill. Read every thread of the Goal's Slack Source. For each thread in which "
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
    return client.get("/company/tasks", params={"goal_id": "product-quality"}).json()[
        "data"
    ]


def wait_until_healthy() -> None:
    for _ in range(60):
        try:
            if httpx.get(BASE_URL + "/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise RuntimeError("AgentOS did not start")


def wait_for_run(client: httpx.Client, routine_id: str, seconds: int) -> Dict[str, Any]:
    """Wait for the Routine's run to end, and return it."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        runs = client.get(f"/company/routines/{routine_id}/runs").json()["data"]
        if runs and runs[0]["status"] not in ("running", "pending", "queued"):
            return runs[0]
        time.sleep(3)
    raise TimeoutError("The Routine run did not end in time")


def main(client: httpx.Client) -> None:
    routine = client.get(
        "/company/routines", params={"goal_id": "product-quality"}
    ).json()["data"][0]
    print(f"Routine '{routine['name']}' reads {CHANNEL}, the last 24 hours.")

    client.post(f"/company/routines/{routine['id']}/trigger").raise_for_status()
    run = wait_for_run(client, routine["id"], 300)
    print(f"Routine run ended: {run['status']}")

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
