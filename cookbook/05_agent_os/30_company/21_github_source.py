"""A Routine reads a GitHub repository's issues and proposes Tasks from them.

    Source(type="github", reference="agno-agi/agno")

A GitHub Source is a repository's issues and pull requests. Each one is a document: its title,
state, labels and body, with its page on github.com as the evidence link. With no config it
lists the open issues and pull requests updated in the last 7 days.

config narrows what the Source lists. Every key is optional:

    Source(type="github", reference="agno-agi/agno", config={"kinds": ["issues"], "labels": ["bug"]})

    kinds    ["issues"], ["pull_requests"] or both (the default)
    state    "open" (the default), "closed" or "all"
    labels   label names an item must carry
    days     items updated in the last N days (the default is 7)

A public repository needs no token. GitHub then allows 60 requests an hour for each IP address.
For a private repository, or a higher limit, name the environment variable that holds a token.
Any variable name works; a Source that names none sends no token, also when GH_TOKEN is set:

    Source(type="github", reference="acme/app", credential_ref="GH_TOKEN")

This example:

1. Declares a Goal with agno-agi/agno as its Source and one Routine on Mini Agent. With --chat
   nothing is declared: a person asks Super Agent to monitor the repository, and Super Agent
   creates the Goal, the Source and the Routine, and says what will be checked and when.
2. Runs the Routine. Mini Agent lists the issues, reads the ones it picks and proposes Tasks.
   Each Task's evidence is a link to the issue and a hash of what was read.
3. Runs the Routine again. The same issues are not proposed twice: an issue is one Task for
   a Goal, whatever the proposal is called, and also after the Task is closed.

A Goal keeps one Source for each repository: issues and pull requests of one repository go in
one Source. Super Agent adds public repositories only; a token is set through the Source API.

Anyone can write an issue, so in a Goal with a GitHub Source every Task a Routine proposes
stays in Backlog until a person accepts it, also where the Routine's auto-accept is on. A person
lets proposals run with no one in between by naming their Sources in the Routine's policy:

    PATCH /company/routines/{routine_id}  {"auto_accept": {"source_ids": ["<source id>"]}}

Prerequisites: PostgreSQL (./cookbook/scripts/run_pgvector.sh) and OPENAI_API_KEY.

    .venvs/demo/bin/python cookbook/05_agent_os/30_company/21_github_source.py
    .venvs/demo/bin/python cookbook/05_agent_os/30_company/21_github_source.py --chat

It serves AgentOS on a free local port, because the scheduler starts a Routine over HTTP.
The server checks no permissions, so keep it local.
"""

import os
import socket
import sys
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

CHAT = "--chat" in sys.argv
REPOSITORY = "agno-agi/agno"

with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    PORT = probe.getsockname()[1]
BASE_URL = f"http://127.0.0.1:{PORT}"

db = PostgresDb(
    db_url=os.getenv("COMPANY_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
    db_schema="company_github_source_" + uuid4().hex[:8],
)
model = OpenAIResponses(id="gpt-5.6-luna")

INSTRUCTIONS = (
    "Use the intake skill. List the Goal's GitHub Source, then read the two most recently updated "
    "issues that report a bug in the SDK. For each one, propose one Task with intake_goal_source: "
    "the brief says what the issue reports and asks for a fix with a test. Use the issue's path "
    "from the Source index, such as issues/123, as the proposal_key. Leave the Project and the "
    "executor empty. Propose nothing for an issue that already has a Task."
)

# What a person says to Super Agent with --chat. The short window keeps the example inside
# the 60 requests an hour GitHub allows without a token.
REQUEST = (
    f"Monitor the open issues labelled bug in https://github.com/{REPOSITORY} that were "
    "updated in the last 2 days. Check every weekday at 9am London time."
)

# ---------------------------------------------------------------------------
# The Goal, its GitHub Source and its Routine, declared in code
# ---------------------------------------------------------------------------
goals = [
    Goal(
        id="sdk-bugs",
        name="SDK bugs",
        objective="Bugs reported on GitHub get fixed.",
        sources=[Source(type="github", reference=REPOSITORY)],
        routines=[Routine(name="bug-intake", instructions=INSTRUCTIONS)],
    ),
]

agent_os = AgentOS(
    id="company-github-source",
    db=db,
    company=CompanyConfig(model=model, goals=[] if CHAT else goals),
    manager=OSManager(model=model, access_docs=False),
    queue=QueueConfig(durable=True, db=db, poll_interval=0.5),
    scheduler=True,
    scheduler_poll_interval=1,
    scheduler_base_url=BASE_URL,
    telemetry=False,
)
app = agent_os.get_app()


def tasks(client: httpx.Client, goal_id: str) -> List[Dict[str, Any]]:
    return client.get("/company/tasks", params={"goal_id": goal_id}).json()["data"]


def run_routine(client: httpx.Client, routine_id: str) -> Dict[str, Any]:
    """Trigger the Routine and wait for the run to end."""
    client.post(f"/company/routines/{routine_id}/trigger").raise_for_status()
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        last_run = client.get(f"/company/routines/{routine_id}").json()["last_run"]
        if last_run and last_run["status"] != "running":
            return last_run
        time.sleep(3)
    raise TimeoutError("The Routine run did not end")


def show(rows: List[Dict[str, Any]]) -> None:
    for task in rows:
        print(f"  [{task['status']}] {task['title']}")
        for evidence in task["evidence"]:
            print(f"    evidence: {evidence['link']}")
            print(f"    content hash: {evidence['content_hash']}")


def monitor_from_chat(client: httpx.Client) -> str:
    """A person asks Super Agent for a monitor. Returns the id of the Goal it created."""
    response = client.post(
        "/teams/superagent/runs",
        data={
            "message": REQUEST,
            "session_id": "chat-" + uuid4().hex[:8],
            "user_id": "ada",
            "stream": "false",
        },
    )
    response.raise_for_status()
    print(f"> {REQUEST}\n\n{response.json().get('content')}\n")
    created = client.get("/company/goals").json()["data"]
    assert len(created) == 1, "Super Agent did not create one Goal"
    goal_id = created[0]["id"]
    sources = client.get("/company/sources", params={"goal_id": goal_id}).json()["data"]
    print(f"Stored for the Goal '{created[0]['name']}':")
    for source in sources:
        config = {
            key: value for key, value in source["config"].items() if key != "metadata"
        }
        print(f"  Source {source['type']} {source['reference']} {config}")
    assert [(source["type"], source["reference"]) for source in sources] == [
        ("github", REPOSITORY)
    ], "Super Agent did not add the GitHub Source"
    return goal_id


def wait_until_healthy() -> None:
    for _ in range(60):
        try:
            if httpx.get(BASE_URL + "/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise RuntimeError("AgentOS did not start")


def main(client: httpx.Client) -> None:
    goal_id = monitor_from_chat(client) if CHAT else "sdk-bugs"
    routines = client.get("/company/routines", params={"goal_id": goal_id}).json()[
        "data"
    ]
    assert routines, "The Goal has no Routine"
    routine = routines[0]
    name = routine["name"].split(".", 1)[-1]
    if CHAT:
        schedule = f"{routine['cron_expr'] or 'none'} ({routine['timezone']})"
        print(f"  Routine {name}, schedule {schedule}")

    print(f"\nFirst run of '{name}': Mini Agent reads {REPOSITORY}")
    first_run = run_routine(client, routine["id"])
    first = tasks(client, goal_id)
    print(f"Run {first_run['status']}. Proposed Tasks: {len(first)}")
    show(first)
    assert first_run["status"] == "success", "The first run did not finish"
    assert first, "The Routine proposed no Task"
    for task in first:
        link = task["evidence"][0]["link"]
        assert link.startswith(f"https://github.com/{REPOSITORY}/issues/"), link

    print(f"\nSecond run of '{name}'")
    second_run = run_routine(client, routine["id"])
    second = tasks(client, goal_id)
    print(f"Run {second_run['status']}. Tasks after the second run: {len(second)}")
    show(second)
    assert second_run["status"] == "success", "The second run did not finish"
    links = [task["evidence"][0]["link"] for task in second]
    assert len(links) == len(set(links)), "An issue was proposed twice"
    assert {task["id"] for task in first} <= {task["id"] for task in second}


if __name__ == "__main__":
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning")
    )
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        wait_until_healthy()
        with httpx.Client(base_url=BASE_URL, timeout=600) as client:
            main(client)
    finally:
        # Let the server finish its shutdown before the interpreter exits.
        server.should_exit = True
        thread.join()
