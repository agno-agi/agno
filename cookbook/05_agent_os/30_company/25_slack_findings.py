"""Try Findings on a local AgentOS with Super Agent, Company and Slack.

Use a development instance with OSManager(proactive=True), the scheduler running,
and a Slack interface serving Super Agent. AGENTOS_PROACTIVE_CHANNEL on the server
sets the destination for the whole company. Invite the bot to the destination
and the source channels. Only use channels safe to share with that audience.
With managed roles, check that the scheduler role has findings:read. Existing
roles keep their permissions on upgrade and can still post decisions without it.
The destination cannot also be a Source. With only one channel, use two
Markdown files as input and reserve the channel for delivery.

Post these as two top-level messages in the last hour, in one or two test channels.

    Sales update. The Northstar pilot is waiting on production credentials until next month.
    Engineering update. Pilot integrations can run in the sandbox without production credentials.

Run this file with the Source channel names as arguments, e.g.

    python 25_slack_findings.py '#dev-sales' '#dev-engineering'

Or save each update in its own file and use paths visible to the AgentOS server.

    python 25_slack_findings.py /app/tmp/sales.md /app/tmp/engineering.md

Each run creates one Goal and an on-demand Routine on localhost. The next
proactive check can post the discovery. Tag the bot in a reply to that post
and ask, “Does Northstar have sandbox access?” The evidence leaves that open.
To allow untagged replies in the thread, set reply_to_thread_after_mention=True
on the Slack interface and subscribe the Slack app to channel message events.

Delivery clears shared Attention and leaves the Finding in Goal history,
with no Task to approve.
"""

from __future__ import annotations

import argparse

import httpx


def try_pilot(
    client: httpx.Client, sources: list[str], goal_id: str | None = None
) -> None:
    if not goal_id:
        goal = (
            client.post(
                "/company/goals",
                json={
                    "name": "Northstar pilot (demo)",
                    "objective": "Help Northstar start integration testing this week.",
                },
            )
            .raise_for_status()
            .json()
        )
        goal_id = goal["id"]
    history = f"/company/goals/{goal_id}/findings"
    print("Goal history", client.base_url.join(history))
    for source in sources:
        fields = (
            {"type": "markdown"}
            if source.endswith(".md")
            else {"type": "slack", "config": {"lookback_hours": 1}}
        )
        result = client.post(
            "/company/sources", json={"goal_id": goal_id, "reference": source, **fields}
        )
        if result.is_error:
            raise RuntimeError(result.json().get("detail", result.status_code))
    routine = (
        client.post(
            "/company/routines",
            json={
                "name": "Check the Northstar pilot",
                "goal_id": goal_id,
                "skills": ["scan-sources", "report-finding"],
                "instructions": "Consider only the Northstar pilot exercise. Look for information one team has that could unblock another. Cite the relevant updates.",
                "auto_accept": False,
            },
        )
        .raise_for_status()
        .json()
    )
    trigger = f"/company/routines/{routine['id']}/trigger"
    print("Scan again with POST", client.base_url.join(trigger))
    run = client.post(trigger).raise_for_status().json()
    if run["status"] != "success":
        raise RuntimeError(run.get("error") or run["status"])
    findings = client.get(history).raise_for_status().json()["data"]
    for finding in findings:
        print(finding["title"])
        for evidence in finding["evidence"]:
            print(evidence["link"] or evidence["source_id"])
    if not findings:
        print("No Finding. Check the channel membership and the age of both messages.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "sources", nargs="+", help="Input channels or Markdown files on the server"
    )
    parser.add_argument(
        "--goal-id",
        help="Reuse a demo Goal after a Source setup error. Pass only missing Sources.",
    )
    args = parser.parse_args()
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=240) as local:
        try_pilot(local, args.sources, args.goal_id)
