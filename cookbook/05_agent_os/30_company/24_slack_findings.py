"""Try Findings on a local AgentOS with Super Agent, Company and Slack.

Use a development instance with OSManager(proactive=True), the scheduler running,
and a Slack interface serving Super Agent. AGENTOS_PROACTIVE_CHANNEL on the server
sets the destination for the whole company. Invite the bot to the destination
and the source channels. Only use channels safe to share with that audience.

Post these as two top-level messages in the last hour, in one or two test channels.

    Sales update. The Northstar pilot is waiting on production credentials until next month.
    Engineering update. Pilot integrations can run in the sandbox without production credentials.

Run this file with the Source channel names as arguments, e.g.

    python 24_slack_findings.py '#dev-sales' '#dev-engineering'

Each run creates one Goal and an on-demand Routine on localhost. The next
proactive check can post the discovery. Ask the bot in that thread whether
Northstar has access. The evidence leaves that open. A delivery clears shared
Attention and leaves the Finding in Goal history, with no Task to approve.
"""

import sys

import httpx


def try_pilot(client: httpx.Client, channels: list[str]) -> None:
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
    for channel in channels:
        client.post(
            "/company/sources",
            json={
                "goal_id": goal_id,
                "type": "slack",
                "reference": channel,
                "config": {"lookback_hours": 1},
            },
        ).raise_for_status()
    routine = (
        client.post(
            "/company/routines",
            json={
                "name": "Check the Northstar pilot",
                "goal_id": goal_id,
                "skills": ["scan-sources", "report-finding"],
                "instructions": "Consider only the Northstar pilot exercise. Look for information one team has that could unblock another. Cite the relevant threads.",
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
            print(evidence["link"])
    if not findings:
        print("No Finding. Check the channel membership and the age of both messages.")


if __name__ == "__main__":
    if not sys.argv[1:]:
        raise SystemExit("Pass one or more Slack test channels as arguments.")
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=240) as local:
        try_pilot(local, sys.argv[1:])
