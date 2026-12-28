"""Attach an earlier task and its test notes to a documentation review."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.company import CompanyManager
from agno.company.files import CompanyFiles
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/company.db")) as db,
    ):
        manager = CompanyManager(db)
        files = CompanyFiles(db)

        checks = manager.create_task(title="Test the Windows installation")
        folder = f"tasks/{checks['id']}"
        files.write(f"{folder}/handoff.md", "Add the activation step to the guide.")
        files.write(f"{folder}/checks.md", "PowerShell worked on Windows 11.")

        # A task reference includes its handoff note and the names of its files.
        review = manager.create_task(
            title="Revise the Windows installation guide",
            user_id="alice",
            context=[{"kind": "task", "ref": checks["id"]}],
        )
        print("Review:", review["title"])
        print("Handoff:", files.read(f"{folder}/handoff.md")["content"])

        # Attach the file itself so the reviewer also gets its text.
        updated = manager.change_task_context(
            review["id"],
            add=[{"kind": "file", "ref": f"{folder}/checks.md"}],
            user_id="alice",
        )
        for item in updated["context"]:
            if item["kind"] == "task":
                previous = manager.get_task(item["ref"])
                print("Task:", previous["title"])
            elif item["kind"] == "file":
                print("Test notes:", files.read(item["ref"])["content"])
