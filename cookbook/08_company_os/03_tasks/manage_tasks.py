"""Assign an installation guide update and follow it through review."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb
from agno.registry import Registry

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/tasks.db")) as db,
    ):
        writer = Agent(id="writer", model="openai:gpt-6.1-terra", db=db)
        manager = CompanyManager(db, registry=Registry(agents=[writer]))

        goal = manager.create(name="Documentation", user_id="alice")
        project = manager.create_project(
            goal_id=goal["id"], name="Refresh the installation guide"
        )
        manager.transition_project(
            project_id=project["id"], target="active", reason="Release approved"
        )
        task = manager.create_task(
            project_id=project["id"],
            title="Update the Windows instructions",
            brief="Add the PowerShell command for activating the environment.",
            user_id="alice",
        )
        print(task["title"], task["status"])

        # Acceptance fixes the brief and executor. It does not run the writer.
        ready = manager.transition_task(
            task_id=task["id"],
            target="ready",
            reason="Alice approved the brief.",
            accepted_by="alice",
            executor_type="agent",
            executor_id=writer.id,
        )
        print(ready["status"], "assigned to", ready["executor_id"])

        for status, reason in [
            ("in_progress", "The writer started the update."),
            ("in_review", "The revised instructions are ready for review."),
            ("done", "Alice verified the command on Windows."),
        ]:
            updated = manager.transition_task(
                task_id=task["id"], target=status, reason=reason, accepted_by="alice"
            )
            print(updated["status"], reason)

        completed, _ = manager.list_tasks(user_id="alice", status="done")
        print("Alice's completed tasks:", [item["title"] for item in completed])
