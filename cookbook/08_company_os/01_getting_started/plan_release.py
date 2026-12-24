"""Plan a documentation release without starting work or calling a model."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.goals import Routine
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager


def plan_release(db: SqliteDb) -> None:
    agent_os = AgentOS(
        db=db,
        manager=OSManager(model=OpenAIResponses(id="gpt-6.1-terra"), access_docs=False),
    )
    company = CompanyManager(db, registry=agent_os.registry)
    goal = company.create(name="Documentation", user_id="alice")
    company.create_source(
        goal_id=goal["id"], type="website", reference="https://docs.agno.com"
    )
    # With no explicit executor, Mini Agent will run this on demand.
    routine = company.create_routine(
        goal_id=goal["id"],
        routine=Routine(name="review-docs", template="intake", auto_accept=False),
        user_id="alice",
        agent_os=agent_os,
    )

    project = company.create_project(
        goal_id=goal["id"], name="Publish release notes", user_id="alice"
    )
    draft = company.create_task(
        project_id=project["id"],
        title="Draft release notes",
        brief="Summarize the reviewed changes.",
        user_id="alice",
    )

    print("Goal:", goal["name"])
    print("Review executor:", routine["target_id"])
    print("Project:", project["name"], project["status"])
    print("Task:", draft["title"], draft["status"])


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "company.db"))
        try:
            plan_release(db)
        finally:
            db.close()
