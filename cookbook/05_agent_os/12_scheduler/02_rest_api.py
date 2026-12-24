"""Run an on-demand greeting once and read its saved history over HTTP."""

from uuid import uuid4

import httpx


def send_greeting(client: httpx.Client) -> None:
    config = client.get("/config")
    config.raise_for_status()
    if config.json()["os_id"] != "scheduler-agent-os":
        raise RuntimeError("Start 01_run_in_agentos.py on port 7777 first.")

    # Omitting cron keeps the schedule idle until you trigger it.
    name = f"greeting-{uuid4().hex}"
    response = client.post(
        "/schedules",
        json={
            "name": name,
            "endpoint": "/agents/scheduled-greeter/runs",
            "payload": {
                "message": "Welcome the new volunteers to their first shift.",
                "session_id": name,
            },
            "timeout_seconds": 120,
        },
    )
    response.raise_for_status()
    schedule = response.json()
    path = f"/schedules/{schedule['id']}"
    print("Created", schedule["name"])

    try:
        triggered = client.post(f"{path}/trigger")
        triggered.raise_for_status()
        run = triggered.json()
        if run["status"] != "success":
            raise RuntimeError(run.get("error") or f"Run ended with {run['status']}.")

        history = client.get(f"{path}/runs")
        history.raise_for_status()
        for item in history.json()["data"]:
            print(f"Run {item['id']}: {item['status']} (attempt {item['attempt']})")
    finally:
        client.delete(path).raise_for_status()


if __name__ == "__main__":
    with httpx.Client(base_url="http://127.0.0.1:7777", timeout=180) as client:
        send_greeting(client)
