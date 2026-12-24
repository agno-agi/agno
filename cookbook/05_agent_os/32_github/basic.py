"""Receive signed GitHub events for one repository and optionally read the issue."""

import asyncio
from os import environ, getenv

import httpx
import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.github import GitHub, GitHubEvent
from agno.utils.github_auth import GitHubAppCredentials
from fastapi import FastAPI


async def read_back(event: GitHubEvent, credentials: GitHubAppCredentials) -> None:
    issue = event.issue or {}
    if event.installation_id is None or not issue:
        return
    try:
        token = await credentials.atoken(event.installation_id)
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"https://api.github.com/repos/{event.repository}/issues/{issue['number']}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                },
            )
        response.raise_for_status()
        print(
            f"Read #{issue['number']} with installation {event.installation_id}'s token: "
            f"{response.json()['state']}, {response.json()['comments']} comments"
        )
    except Exception as exc:
        # The webhook handler has already recorded this event.
        print(f"Could not read #{issue['number']} with the App's token: {exc}")


def app() -> FastAPI:
    credentials = GitHubAppCredentials() if getenv("GITHUB_APP_ID") else None
    received: list[GitHubEvent] = []
    follow_ups: set[asyncio.Task] = set()

    async def record(event: GitHubEvent) -> dict:
        # Record the delivery before acknowledging it. Use durable storage in production.
        received.append(event)
        issue = event.issue or {}
        print(
            f"{event.kind} on {event.repository} #{issue.get('number')} by {event.sender}: {issue.get('title')}"
        )

        # Keep a reference to slow work until the task finishes.
        if credentials is not None and event.installation_id is not None:
            task = asyncio.create_task(read_back(event, credentials))
            follow_ups.add(task)
            task.add_done_callback(follow_ups.discard)
        return {"received": len(received)}

    github = GitHub(
        record,
        repositories=[environ["GITHUB_REPOSITORY"]],
        webhook_secret=environ["GITHUB_WEBHOOK_SECRET"],
    )
    agent_os = AgentOS(
        id="github-events",
        db=SqliteDb(db_file="tmp/github_events.db"),
        interfaces=[github],
        telemetry=False,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
