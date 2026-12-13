"""Discover a way to unblock a customer pilot across two Sources.

Set OPENAI_API_KEY and run this file. It starts a local AgentOS with two
fictional Markdown updates and an on-demand Routine. The second scan should
stay quiet even after someone acknowledges the first Finding.

For Slack, replace the two files with channels the company can share, e.g.
Source(type="slack", reference="#sales", config={"lookback_hours": 168}).
See 22_slack_channel_source.py for Slack setup.
"""

import socket
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn
from agno.company import Goal, Routine, Source
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, CompanyConfig


def pilot_goal(directory: Path) -> Goal:
    sales = directory / "sales.md"
    sales.write_text(
        "Acme has postponed integration testing until production credentials arrive next month."
    )
    engineering = directory / "engineering.md"
    engineering.write_text(
        "All pilot integrations can now be tested in the sandbox without production credentials."
    )
    return Goal(
        id="pilots",
        name="Customer pilots",
        objective="Help us get customer pilots moving.",
        sources=[
            Source(type="markdown", reference=str(sales)),
            Source(type="markdown", reference=str(engineering)),
        ],
        routines=[
            Routine(
                name="Check customer pilots",
                skills=["scan-sources", "report-finding"],
                instructions="Look for stalled pilots and information one team has that could unblock another.",
            )
        ],
    )


def check_pilot(client: httpx.Client) -> None:
    routine = client.get("/company/routines").raise_for_status().json()["data"][0]
    trigger = f"/company/routines/{routine['id']}/trigger"
    history = "/company/goals/pilots/findings"
    inbox = "/company/attention/items?kind=finding"

    def scan() -> None:
        run = client.post(trigger).raise_for_status().json()
        assert run["status"] == "success", run.get("error")

    scan()
    (item,) = client.get(inbox).raise_for_status().json()["data"]
    path = "/company/findings/" + item["record_id"]
    finding = client.get(path).raise_for_status().json()
    for field in (
        "title",
        "finding",
        "why_it_matters",
        "uncertainty",
        "recommendation",
    ):
        if finding[field]:
            print(finding[field])
    for source in finding["evidence"]:
        print(source["link"] or source["source_id"])
    assert len({source["source_id"] for source in finding["evidence"]}) == 2

    client.post(path + "/acknowledge").raise_for_status()
    scan()
    assert not client.get(inbox).raise_for_status().json()["data"]
    (saved,) = client.get(history).raise_for_status().json()["data"]
    assert saved["id"] == finding["id"] and saved["acknowledged_at"]
    assert not client.get("/company/tasks").raise_for_status().json()["data"]
    print("One Finding in the Goal history. Nothing waiting in Attention.")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        directory = Path(tmp)
        db = SqliteDb(db_file=str(directory / "company.db"))
        agent_os = AgentOS(
            db=db,
            company=CompanyConfig(
                model=OpenAIResponses(id="gpt-5.6-luna"),
                goals=[pilot_goal(directory)],
            ),
            scheduler=True,
            scheduler_base_url=url,
            telemetry=False,
        )
        server = uvicorn.Server(uvicorn.Config(agent_os.get_app(), log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]})
        thread.start()
        try:
            while thread.is_alive() and not server.started:
                time.sleep(0.1)
            with httpx.Client(base_url=url, timeout=180) as client:
                check_pilot(client)
        finally:
            server.should_exit = True
            thread.join()
            db.close()
