"""Take a documentation project from planning to publication."""

from tempfile import TemporaryDirectory

from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=f"{directory}/projects.db")
        manager = CompanyManager(db)
        goal = manager.create(name="Documentation", user_id="alice")
        guide = manager.create_project(
            goal_id=goal["id"], name="Refresh the installation guide", user_id="alice"
        )
        manager.create_project(
            goal_id=goal["id"], name="Record a walkthrough", user_id="bob"
        )

        projects, _ = manager.list_projects(user_id="alice")
        for project in projects:
            print(project["name"], project["status"])

        started = manager.transition_project(
            project_id=guide["id"],
            target="active",
            reason="The release candidate is ready to test.",
            accepted_by="alice",
        )
        print(started["name"], started["status"])

        published = manager.transition_project(
            project_id=guide["id"],
            target="done",
            reason="The new instructions are live.",
            accepted_by="alice",
        )
        print(published["name"], published["status"])

        manager.delete_project(guide["id"], user_id="alice")
        remaining, _ = manager.list_projects()
        print("After archiving:", [project["name"] for project in remaining])
        restored = manager.restore_project(guide["id"], user_id="alice")
        if restored:
            print("Restored:", restored["name"], restored["status"])
        db.close()
