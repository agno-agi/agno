"""
GitHub Issue Triggers
=====================

A trigger starts a run of an agent when an event arrives. Here a new issue on a repository
starts Issue Triager, and a later comment on that issue continues the same session:

    Trigger(
        name="triage-issues",
        on=github.on("issues.opened"),
        agent=triager,
        input="Triage this issue...",
        continue_on="issue_comment.created",
    )

1. Someone opens an issue. GitHub sends issues.opened, and the trigger starts a run whose
   message is the input followed by the issue, marked as information from outside.
2. Issue Triager posts one triage comment on the issue with its own tool.
3. Someone replies on the issue. GitHub sends issue_comment.created, and the trigger runs the
   agent again in the same session, so it remembers what it asked.
4. A comment on an issue the trigger never started is ignored. So is anyone GitHub does not show
   as an owner, member or collaborator of the repository, unless on() is given allow="anyone".

Check locally, without GitHub (sends signed deliveries in process; the agent has no tools):
    export OPENAI_API_KEY=...
    .venvs/demo/bin/python cookbook/05_agent_os/34_triggers/github_issues.py --check

Serve for a repository you own (see README.md for the webhook):
    export GITHUB_REPOSITORY=owner/name
    export GITHUB_WEBHOOK_SECRET=$(openssl rand -hex 32)
    export GITHUB_ACCESS_TOKEN=<a token with Issues: read and write on the repository>
    export OPENAI_API_KEY=...
    .venvs/demo/bin/python cookbook/05_agent_os/34_triggers/github_issues.py
    ngrok http 7777      # in another terminal
"""

import hashlib
import hmac
import json
import sys
import time
from os import getenv
from typing import Any, Dict

import httpx
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.github import GitHub, GitHubEvent
from agno.triggers import Trigger

check = "--check" in sys.argv
REPOSITORY = "agno-agi/agno" if check else getenv("GITHUB_REPOSITORY", "")
SECRET = "local-check-secret" if check else getenv("GITHUB_WEBHOOK_SECRET")
if not check and not (REPOSITORY and SECRET and getenv("GITHUB_ACCESS_TOKEN")):
    raise SystemExit(
        "Set GITHUB_REPOSITORY (owner/name), GITHUB_WEBHOOK_SECRET and GITHUB_ACCESS_TOKEN."
    )

# Every comment the agent posts ends with this, so its own comments start no run.
MARKER = "<!-- posted by issue-triager -->"

# ---------------------------------------------------------------------------
# Create the agent
# ---------------------------------------------------------------------------


def comment_on_issue(issue_number: int, body: str) -> str:
    """Post a comment on an issue of the repository.

    Args:
        issue_number: The issue's number, such as 7.
        body: The comment, in Markdown.
    """
    response = httpx.post(
        f"https://api.github.com/repos/{REPOSITORY}/issues/{issue_number}/comments",
        headers={
            "Authorization": "Bearer " + str(getenv("GITHUB_ACCESS_TOKEN")),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={"body": f"{body}\n\n{MARKER}"},
        timeout=20,
    )
    response.raise_for_status()
    return json.dumps({"posted": response.json()["html_url"]})


db = SqliteDb(db_file="tmp/triggers.db")

triager = Agent(
    id="issue-triager",
    name="Issue Triager",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    tools=[] if check else [comment_on_issue],
    add_history_to_context=True,
    instructions=[
        "You triage issues of a GitHub repository.",
        "For a new issue: say whether it is a bug, a feature request or a question, and ask for "
        "what is missing to act on it.",
        "For a reply on an issue you already triaged: answer it using what was said before.",
        "Write the triage as your answer."
        if check
        else "Post exactly one comment with comment_on_issue, then stop.",
    ],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Create the trigger
# ---------------------------------------------------------------------------
github = GitHub(repositories=REPOSITORY, webhook_secret=SECRET)


def skip_own_comments(event: GitHubEvent):
    # A comment posted with a personal token is sent back as a comment by a person. Without this,
    # the agent's own comment would continue the session and it would answer itself.
    if event.comment and MARKER in (event.comment.get("body") or ""):
        return False
    return None


triage_issues = Trigger(
    name="triage-issues",
    on=github.on("issues.opened"),
    agent=triager,
    input="Triage this issue.",
    continue_on="issue_comment.created",
    prepare=skip_own_comments,
)

# ---------------------------------------------------------------------------
# Create AgentOS
# ---------------------------------------------------------------------------
agent_os = AgentOS(
    id="github-triggers",
    description="A new GitHub issue starts Issue Triager",
    agents=[triager],
    db=db,
    interfaces=[github],
    triggers=[triage_issues],
    telemetry=False,
)
app = agent_os.get_app()


def run_check() -> None:
    from fastapi.testclient import TestClient

    def issue(number: int, sender: str, association: str) -> Dict[str, Any]:
        return {
            "action": "opened",
            "repository": {"full_name": REPOSITORY},
            "sender": {"login": sender, "type": "User"},
            "issue": {
                "number": number,
                "title": "Export to CSV fails on large tables",
                "body": "Exporting a table with more than 10,000 rows returns a 500.",
                "html_url": f"https://github.com/{REPOSITORY}/issues/{number}",
                "user": {"login": sender},
                "author_association": association,
            },
        }

    def comment(number: int, body: str) -> Dict[str, Any]:
        payload = issue(number, "alice", "MEMBER")
        payload["action"] = "created"
        payload["sender"] = {"login": "bob", "type": "User"}
        payload["comment"] = {
            "id": 1,
            "body": body,
            "user": {"login": "bob"},
            "author_association": "MEMBER",
        }
        return payload

    with TestClient(app) as client:

        def deliver(
            event: str, payload: Dict[str, Any], delivery: str
        ) -> Dict[str, Any]:
            body = json.dumps(payload).encode()
            signature = (
                "sha256="
                + hmac.new(str(SECRET).encode(), body, hashlib.sha256).hexdigest()
            )
            response = client.post(
                "/github/events",
                content=body,
                headers={
                    "X-GitHub-Event": event,
                    "X-GitHub-Delivery": delivery,
                    "X-Hub-Signature-256": signature,
                },
            )
            answer = response.json()
            print(f"{delivery}: {json.dumps(answer)}")
            return answer

        def finished(run: Dict[str, Any]) -> str:
            # The run was started in the background: wait for it, then show what it wrote.
            for _ in range(120):
                found = client.get(
                    f"/agents/issue-triager/runs/{run['run_id']}",
                    params={"session_id": run["session_id"]},
                ).json()
                if found.get("status") in ("COMPLETED", "ERROR", "CANCELLED"):
                    return str(found.get("content"))
                time.sleep(1)
            return "the run did not finish in two minutes"

        opened = deliver("issues", issue(1, "alice", "MEMBER"), "d-1")
        first = opened["result"]["triggers"][0]
        print(f"\nTriage:\n{finished(first)}\n")
        # GitHub redelivers with the same X-GitHub-Delivery: no second run.
        deliver("issues", issue(1, "alice", "MEMBER"), "d-1")
        # A reply on the issue continues the session the trigger started.
        replied = deliver(
            "issue_comment",
            comment(1, "It happens on version 3.2, on Postgres."),
            "d-2",
        )
        second = replied["result"]["triggers"][0]
        assert second["session_id"] == first["session_id"], (first, second)
        print(f"\nReply:\n{finished(second)}\n")
        # A comment on an issue the trigger never started, and someone outside the repository.
        other = deliver("issue_comment", comment(2, "Any update?"), "d-3")
        outsider = deliver("issues", issue(3, "mallory", "NONE"), "d-4")
        assert other["result"]["triggers"][0]["status"] == "ignored"
        assert outsider["result"]["triggers"][0]["status"] == "ignored"
        print(
            "Two runs in one session for issue 1. The redelivery, the comment on issue 2 and "
            "the issue from outside the repository started nothing."
        )


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if check:
        run_check()
    else:
        print(f"Webhook URL: <your public URL>/github/events for {REPOSITORY}")
        agent_os.serve(app="github_issues:app", port=7777, reload=False)
