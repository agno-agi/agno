"""Compare a one-off task with work that belongs to a Goal."""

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

        typo = manager.create_task(title="Fix a typo on the pricing page")
        default = manager.get_project(typo["project_id"])
        print(typo["title"], "uses the", default["name"], "project")

        # A project with a finish line can stand on its own.
        release = manager.create_project(name="Publish the Windows guide")
        manager.create_task(
            title="Test the new PowerShell command", project_id=release["id"]
        )

        # A task inherits its project's goal when there is one.
        goal = manager.create(name="Keep installation instructions current")
        review = manager.create_project(
            name="Audit the installation guide", goal_id=goal["id"]
        )
        manager.create_task(
            title="Check supported Python versions", project_id=review["id"]
        )

        for has_goal, label in [(False, "Without a goal"), (True, "With a goal")]:
            tasks, _ = manager.list_tasks(has_goal=has_goal)
            print(label, [task["title"] for task in tasks])
