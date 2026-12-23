"""Delete archived Projects and Tasks automatically, for a Goal that opts in.

Prerequisites: Install agno, sqlalchemy, fastapi, httpx, croniter and pytz.
Run: .venv/bin/python cookbook/05_agent_os/30_company/26_auto_delete_archived.py
Try: Set delete_archived_after_days to 30, or remove it to keep archived work.
This example makes no model calls and does not start a scheduler.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

from agno.agent import Agent
from agno.company import CompanyManager, Goal, Routine
from agno.company.routines import load_routine_skills
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, CompanyConfig
from agno.tools.company import CompanyTools
from fastapi.testclient import TestClient

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "company.db"))
        housekeeper = Agent(
            id="housekeeper",
            db=db,
            tools=[CompanyTools(db)],
            skills=load_routine_skills(),
            telemetry=False,
        )
        goal = Goal(
            name="Documentation",
            objective="Keep docs current with released SDK behavior",
            # Off unless set. 0 deletes on the next Refresh; a real Goal would use 30.
            metadata={"delete_archived_after_days": 0},
            routines=[
                # Refresh does the cleanup each time it runs.
                Routine(
                    name="refresh",
                    template="refresh",
                    executor_type="agent",
                    executor_id=housekeeper.id,
                    cron="0 3 * * *",
                )
            ],
        )
        agent_os = AgentOS(
            db=db,
            agents=[housekeeper],
            company=CompanyConfig(goals=[goal]),
            telemetry=False,
        )
        with TestClient(agent_os.get_app()) as client:
            goal_id = client.get("/company/goals").json()["data"][0]["id"]
            task = client.post(
                "/company/tasks", json={"goal_id": goal_id, "title": "Old draft"}
            ).json()
            client.post("/company/tasks/" + task["id"] + "/archive")
            archived = client.get(
                "/company/tasks", params={"goal_id": goal_id, "show": "archived"}
            ).json()["data"]
            assert [row["id"] for row in archived] == [task["id"]]
            sleep(1.1)

            # The Routine runs this on its schedule.
            result = CompanyManager(db).refresh(goal_id)
            assert result["deleted_tasks"] == [task["id"]]
            remaining = client.get(
                "/company/tasks", params={"goal_id": goal_id, "show": "all"}
            ).json()["data"]
            assert remaining == []
        db.close()
        print("Refresh deleted the archived Task for good.")
