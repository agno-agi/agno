"""Delete archived Goals, Projects and Tasks automatically after a number of days.

Prerequisites: Install agno, sqlalchemy, fastapi, httpx, croniter and pytz.
Run: .venv/bin/python cookbook/05_agent_os/30_company/26_auto_delete_archived.py
Try: Set delete_archived_after_days to 30, or remove it to keep archived work.
This example makes no model calls and does not start a scheduler.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

from agno.agent import Agent
from agno.company import CompanyManager, Goal
from agno.company.refresh import delete_archived
from agno.db.sqlite import SqliteDb
from agno.goals import GoalsConfig
from agno.os import AgentOS
from fastapi.testclient import TestClient

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "company.db"))
        writer = Agent(id="writer", db=db, telemetry=False)
        config = GoalsConfig(
            goals=[Goal(name="Documentation"), Goal(name="Old launch")],
            # Off unless set. 0 deletes on the next cleanup; a real company would use 30.
            delete_archived_after_days=0,
        )
        agent_os = AgentOS(db=db, agents=[writer], goals=config, telemetry=False)
        with TestClient(agent_os.get_app()) as client:
            goals = {
                row["name"]: row["id"]
                for row in client.get("/company/goals").json()["data"]
            }
            task = client.post(
                "/company/tasks",
                json={"goal_id": goals["Documentation"], "title": "Old draft"},
            ).json()
            client.post("/company/tasks/" + task["id"] + "/archive")
            client.post("/company/goals/" + goals["Old launch"] + "/archive")
            sleep(1.1)

            # Company's hourly automation runs this cleanup when the setting is on.
            deleted = delete_archived(
                CompanyManager(db), config.delete_archived_after_days
            )
            assert deleted["goals"] == [goals["Old launch"]]
            assert deleted["tasks"] == [task["id"]]
            remaining = client.get("/company/goals", params={"show": "all"}).json()
            assert [row["name"] for row in remaining["data"]] == ["Documentation"]
        db.close()
        print("The archived Goal and Task were deleted for good.")
