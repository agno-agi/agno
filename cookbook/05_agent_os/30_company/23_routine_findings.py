"""Two on-demand Routines report Findings from Markdown Sources on a local AgentOS.

Run with OPENAI_API_KEY set. The demo creates a temporary SQLite database and five Markdown files.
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


def examples(root: Path) -> list[Goal]:
    def source(name: str, files: dict[str, str]) -> Source:
        directory = root / name
        directory.mkdir()
        for file, content in files.items():
            (directory / file).write_text(content)
        return Source(id=name, type="markdown", reference=str(directory))

    sales = source(
        "sales",
        {
            "pilot.md": "The Northwind pilot is waiting for production credentials to start testing."
        },
    )
    engineering = source(
        "engineering",
        {
            "sandbox.md": "Integration testing can start in the sandbox while production credentials are pending."
        },
    )
    support = source(
        "support",
        {
            f"{customer}.md": f"{customer} reports a webhook delivery timeout after 30 seconds."
            for customer in ("Northwind", "Contoso", "Fabrikam")
        },
    )
    return [
        Goal(
            id="pilots",
            name="Help customer pilots get moving",
            sources=[sales, engineering],
            routines=[
                Routine(
                    name="pilot-review",
                    instructions="Read the Markdown documents in Sales and Engineering. Report a Finding if their updates together could unblock a pilot. Cite both documents, say what is unknown about access, and leave the follow-up to the team.",
                )
            ],
        ),
        Goal(
            id="webhooks",
            name="Improve webhook reliability",
            sources=[support],
            routines=[
                Routine(
                    name="support-review",
                    instructions="Read all three customer reports. If they describe the same failure, report one Finding with all three citations. Include one proposed Task in that call to investigate the timeout and prepare a fix.",
                )
            ],
        ),
    ]


def scan(client: httpx.Client, goal: str):
    routine = (
        client.get("/company/routines", params={"goal_id": goal})
        .raise_for_status()
        .json()["data"][0]
    )
    run = (
        client.post(f"/company/routines/{routine['id']}/trigger")
        .raise_for_status()
        .json()
    )
    assert run["status"] == "success", run.get("error")


def check(client: httpx.Client):
    def findings(goal):
        return (
            client.get(f"/company/goals/{goal}/findings")
            .raise_for_status()
            .json()["data"]
        )

    def attention(goal):
        return (
            client.get("/company/attention/items", params={"goal_id": goal})
            .raise_for_status()
            .json()["data"]
        )

    scan(client, "pilots")
    (pilot,) = findings("pilots")
    assert {item["source_id"] for item in pilot["evidence"]} == {"sales", "engineering"}
    for item in pilot["evidence"]:
        text = client.get(item["open_url"]).raise_for_status().text
        assert (
            "production credentials" if item["source_id"] == "sales" else "sandbox"
        ) in text
    assert pilot["task_id"] is None
    (item,) = attention("pilots")
    assert (item["kind"], item["record_id"]) == ("finding", pilot["id"])
    path = f"/company/findings/{pilot['id']}"
    ack = (
        client.post(path + "/acknowledge", json={"user_id": "alex"})
        .raise_for_status()
        .json()
    )
    assert (
        client.post(path + "/acknowledge", json={"user_id": "sam"})
        .raise_for_status()
        .json()
        == ack
    )
    assert ack["acknowledged_by"] == "alex" and not attention("pilots")
    scan(client, "pilots")
    assert findings("pilots") == [ack] and not attention("pilots")
    print(
        f"{pilot['title']} (two Sources, acknowledged by Alex, quiet on the next run)"
    )

    scan(client, "webhooks")
    (webhook,) = findings("webhooks")
    assert len({item["link"] for item in webhook["evidence"]}) == 3
    (proposal,) = attention("webhooks")
    assert proposal["kind"] == "proposed" and proposal["finding_id"] == webhook["id"]
    assert proposal["reason"] == webhook["why_it_matters"]
    task = client.get(f"/company/tasks/{webhook['task_id']}").raise_for_status().json()
    assert task["id"] == proposal["record_id"] and task["status"] == "backlog"
    assert task["metadata"]["finding_id"] == webhook["id"]
    print(f"{webhook['title']} (three citations, one proposed Task in Attention)")


if __name__ == "__main__":
    with TemporaryDirectory() as scratch, socket.socket() as listener:
        root = Path(scratch)
        listener.bind(("127.0.0.1", 0))
        base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        model = OpenAIResponses(id="gpt-5.6-luna")
        db = SqliteDb(db_file=str(root / "company.db"))
        agent_os = AgentOS(
            db=db,
            company=CompanyConfig(goals=examples(root), model=model),
            scheduler=True,
            scheduler_base_url=base_url,
            telemetry=False,
        )
        server = uvicorn.Server(uvicorn.Config(agent_os.get_app(), log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]})
        thread.start()
        try:
            with httpx.Client(base_url=base_url, timeout=240) as client:
                for _ in range(150):
                    if server.started:
                        break
                    if not thread.is_alive():
                        raise RuntimeError("Local AgentOS failed to start")
                    time.sleep(0.1)
                check(client)
        finally:
            server.should_exit = True
            thread.join()
            db.close()
