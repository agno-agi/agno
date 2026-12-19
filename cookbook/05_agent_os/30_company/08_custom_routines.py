"""Compose Routine skills with custom instructions and save an agent-discovered website Source.

Run: .venv/bin/python cookbook/05_agent_os/30_company/08_custom_routines.py
The example makes no model calls, website requests, or outbound deliveries.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.company import Goal, Routine, Source
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, CompanyConfig
from agno.run.base import RunContext
from agno.tools.company import CompanyTools
from fastapi.testclient import TestClient

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "company.db"))
        tools = CompanyTools(db)
        researcher = Agent(id="researcher", tools=[tools], db=db, telemetry=False)
        release_notes = Path(directory) / "releases.md"
        release_notes.write_text("# Releases\n\nCurrent deployment is up to date.\n")
        goal = Goal(
            id="research",
            name="Research",
            sources=[
                Source(id="releases", type="markdown", reference=str(release_notes))
            ],
            routines=[
                Routine(
                    name="watch",
                    executor_type="agent",
                    executor_id="researcher",
                    skills=["scan-sources", "propose-task"],
                    instructions="Find relevant release pages. Save useful website Sources. Propose a Task "
                    "only for a release that requires a change to our deployment.",
                )
            ],
        )
        agent_os = AgentOS(
            db=db,
            agents=[researcher],
            company=CompanyConfig(goals=[goal]),
            telemetry=False,
        )
        with TestClient(agent_os.get_app()) as client:
            routine = client.get("/company/routines").json()["data"][0]
            assert routine["payload"]["metadata"]["template"] is None
            assert routine["payload"]["metadata"]["skills"] == [
                "scan-sources",
                "propose-task",
            ]
            assert "intake_goal_source" in routine["payload"]["message"]
            path = "/company/routines/" + routine["id"]
            assert client.get(path).json() == routine
            assert routine["schedule_type"] == "on_demand"
            assert routine["enabled"] and routine["next_run_at"] is None
            assert routine["last_run"] is None
            # An on-demand Routine has no schedule to pause, and it is already enabled.
            assert client.post(path + "/pause").status_code == 409
            assert client.post(path + "/resume").status_code == 409
            scheduled = client.patch(path, json={"cron": "0 9 * * *"}).json()
            assert (
                scheduled["schedule_type"] == "scheduled" and scheduled["next_run_at"]
            )
            manual = client.patch(path, json={"cron": None}).json()
            assert (
                manual["schedule_type"] == "on_demand" and manual["next_run_at"] is None
            )
            (release_source,) = client.get("/company/sources").json()["data"]
            assert release_source["id"] == "releases"
            # The runtime injects these identities during a real agent run.
            context = RunContext(
                run_id="example-discovery", session_id="example-session"
            )
            index = json.loads(
                tools.read_goal_source("releases", _agno_run_context=context)
            )
            assert index["data"][0]["path"] == release_notes.name
            arguments = dict(
                goal_id="research",
                reference="https://docs.agno.com/",
                _agno_agent=researcher,
                _agno_run_context=context,
            )
            source = json.loads(tools.add_goal_source(**arguments))
            assert json.loads(tools.add_goal_source(**arguments))["id"] == source["id"]
            assert source["config"]["metadata"]["agent_id"] == "researcher"
            print("Created a custom Routine with a local release notes Source.")
            print("Repeated website discovery reused one attributed Source.")
            assert client.post("/company/sources/" + source["id"] + "/archive").status_code == 200
            (release_source,) = client.get("/company/sources").json()["data"]
            assert release_source["id"] == "releases"
            print("The human archived the discovered Source.")
        db.close()
