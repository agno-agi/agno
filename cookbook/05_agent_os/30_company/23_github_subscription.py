"""A GitHub Source subscribes to events: a new issue becomes a Task the moment it is opened.

    Source(type="github", reference="agno-agi/agno", subscribe=["issues.opened", "issue_comment.created"])

A Routine reads a Source on a schedule. A Source that subscribes also receives events as they
happen, through the GitHub interface on AgentOS. Three things are involved:

    GitHub()      The connection, declared once. It serves the webhook URL and checks each
                  delivery's signature. With no handler it gives its events to Company.
    Source        The repository a Goal watches. A Routine can read it too.
    subscribe     The events the Source receives as they happen. True means all of them.

One rule covers every event. An event about an issue the Goal has no Task for proposes a Task in
the Goal's Backlog, when the event can start work. An event about an issue that has a Task is
recorded on that Task:

    issues.opened, issues.reopened   Propose a Task, with the issue as its evidence.
    issue_comment.created            Recorded in tasks/<task-id>/github.md, which is attached to
                                     the Task so its next run is given it.
    issues.closed                    Recorded. A Task nobody accepted yet is cancelled.

An issue is one Task for a Goal, whether a Routine read it or GitHub sent it. Anyone can write an
issue, so the Task waits in Backlog for a person and nothing runs until it is accepted. The
Source's filters (kinds, labels, state) apply to what is proposed.

Check locally, without GitHub or a model (sends signed deliveries in process):
    .venvs/demo/bin/python cookbook/05_agent_os/30_company/23_github_subscription.py --check

Serve for a GitHub App or a repository webhook (see cookbook/05_agent_os/32_github/README.md):
    export GITHUB_WEBHOOK_SECRET=<the webhook's secret>
    export GITHUB_REPOSITORY=owner/name
    .venvs/demo/bin/python cookbook/05_agent_os/30_company/23_github_subscription.py
    # In another terminal; the webhook's payload URL is <ngrok URL>/github/events:
    ngrok http 7777
    # Open an issue, then: curl localhost:7777/company/tasks
"""

import hashlib
import hmac
import json
import sys
from os import getenv
from typing import Any, Dict, Optional
from uuid import uuid4

from agno.company import Goal, Source
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, CompanyConfig
from agno.os.interfaces.github import GitHub

CHECK = "--check" in sys.argv
SECRET = "local-check-secret" if CHECK else getenv("GITHUB_WEBHOOK_SECRET")
REPOSITORY = "agno-agi/agno" if CHECK else getenv("GITHUB_REPOSITORY", "agno-agi/agno")

# ---------------------------------------------------------------------------
# The Goal and its subscribed Source
# ---------------------------------------------------------------------------
goals = [
    Goal(
        id="sdk-bugs",
        name="SDK bugs",
        objective="Bugs reported on GitHub get fixed.",
        sources=[
            Source(
                type="github",
                reference=REPOSITORY,
                config={"kinds": ["issues"], "labels": ["bug"]},
                subscribe=[
                    "issues.opened",
                    "issues.reopened",
                    "issue_comment.created",
                    "issues.closed",
                ],
            )
        ],
    ),
]

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------
# SQLite keeps the example self-contained. Use PostgreSQL in production.
db_file = (
    f"tmp/github_subscription_{uuid4().hex[:8]}.db"
    if CHECK
    else "tmp/github_subscription.db"
)

agent_os = AgentOS(
    id="company-github-subscription",
    description="New GitHub issues become Company Tasks as they are opened",
    db=SqliteDb(db_file=db_file),
    company=CompanyConfig(goals=goals),
    # No handler and no repository list: the subscribed Sources decide what is acted on.
    interfaces=[GitHub(webhook_secret=SECRET)],
    telemetry=False,
)
app = agent_os.get_app()


def run_check() -> None:
    from fastapi.testclient import TestClient

    def issue(
        number: int, labels: Any = ("bug",), state: str = "open"
    ) -> Dict[str, Any]:
        return {
            "number": number,
            "title": f"Export fails on large files ({number})",
            "state": state,
            "body": "Exporting a 2 GB file returns a 500.",
            "labels": [{"name": label} for label in labels],
            "updated_at": "2099-01-01T00:00:00Z",
            "html_url": f"https://github.com/{REPOSITORY}/issues/{number}",
            "user": {"login": "alice"},
        }

    def deliver(
        client: TestClient,
        event: str,
        action: str,
        item: Dict[str, Any],
        sender: str = "alice",
        comment: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "action": action,
            "repository": {"full_name": REPOSITORY},
            "sender": {"login": sender, "type": "User"},
            "issue": item,
        }
        if comment is not None:
            payload["comment"] = {
                "id": 1,
                "body": comment,
                "html_url": item["html_url"] + "#issuecomment-1",
                "user": {"login": sender},
            }
        body = json.dumps(payload).encode()
        headers = {
            "X-GitHub-Event": event,
            "X-GitHub-Delivery": uuid4().hex,
            "X-Hub-Signature-256": "sha256="
            + hmac.new(str(SECRET).encode(), body, hashlib.sha256).hexdigest(),
        }
        response = client.post("/github/events", content=body, headers=headers)
        response.raise_for_status()
        result = response.json().get("result") or response.json()
        outcome = [entry["action"] for entry in result.get("tasks", [])] or result.get(
            "reason"
        )
        print(f"{event}.{action} #{item['number']} by {sender}: {outcome}")
        return result

    def tasks(client: TestClient) -> Any:
        return client.get("/company/tasks", params={"goal_id": "sdk-bugs"}).json()[
            "data"
        ]

    with TestClient(app) as client:
        opened = deliver(client, "issues", "opened", issue(1))
        task_id = opened["tasks"][0]["task_id"]
        # The same issue again, as after a restart: the Task that is there is found.
        deliver(client, "issues", "opened", issue(1))
        # Outside the Source's label filter: nothing is proposed.
        deliver(client, "issues", "opened", issue(2, labels=("question",)))
        deliver(
            client,
            "issue_comment",
            "created",
            issue(1),
            sender="bob",
            comment="Same here on 3.3.1.",
        )
        # A comment on an issue the Goal does not track starts nothing.
        deliver(
            client, "issue_comment", "created", issue(3), sender="bob", comment="Bump"
        )

        rows = tasks(client)
        assert len(rows) == 1 and rows[0]["status"] == "backlog", rows
        print(
            f"\nOne Task in Backlog: {rows[0]['title']!r}, origin {rows[0]['origin']}, "
            f"evidence {rows[0]['evidence'][0]['link']}"
        )
        activity = client.get(f"/company/tasks/{task_id}/files/github.md")
        activity.raise_for_status()
        print("\n" + activity.json()["content"])

        deliver(
            client, "issues", "closed", issue(1, state="closed"), sender="maintainer"
        )
        assert tasks(client)[0]["status"] == "cancelled"
        deliver(client, "issues", "reopened", issue(1))
        assert tasks(client)[0]["status"] == "backlog"
        print(
            "\nClosing the issue cancelled the Task nobody had accepted; reopening returned it to Backlog."
        )


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if CHECK:
        run_check()
    else:
        if not SECRET:
            raise SystemExit("Set GITHUB_WEBHOOK_SECRET to the webhook's secret.")
        print(
            f"Subscribed to issues on {REPOSITORY}. Webhook payload URL: <public URL>/github/events"
        )
        agent_os.serve(app="23_github_subscription:app", port=7777, reload=False)
