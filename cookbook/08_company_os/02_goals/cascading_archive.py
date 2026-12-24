"""Restore a Goal while leaving an earlier draft in the archive."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/company.db")) as db,
    ):
        manager = CompanyManager(db)

        goal = manager.create(name="Keep installation guides current")
        project = manager.create_project(
            goal_id=goal["id"], name="Update the Windows guide"
        )
        draft = manager.create_task(
            project_id=project["id"], title="Review the old draft"
        )
        manager.create_task(
            project_id=project["id"], title="Check the new installation steps"
        )

        # Archive the obsolete draft before putting the whole goal on hold.
        manager.delete_task(draft["id"])
        manager.delete(goal["id"])
        projects, _ = manager.list_projects(goal_id=goal["id"])
        tasks, _ = manager.list_tasks(goal_id=goal["id"])
        print("After archiving:", len(projects), "projects and", len(tasks), "tasks")

        manager.restore(goal["id"])
        projects, _ = manager.list_projects(goal_id=goal["id"])
        tasks, _ = manager.list_tasks(goal_id=goal["id"])
        print("Restored projects:", [item["name"] for item in projects])
        print("Restored tasks:", [item["title"] for item in tasks])

        manager.restore_task(draft["id"])
        tasks, _ = manager.list_tasks(goal_id=goal["id"])
        print("After restoring the draft:", [item["title"] for item in tasks])
