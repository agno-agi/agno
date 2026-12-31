"""Update a Goal's status page and record a release decision."""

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
        goal = manager.create(name="Documentation", user_id="alice")

        # Version zero creates a page only if it does not already exist.
        manager.write_wiki(
            goal_id=goal["id"],
            path="status.md",
            content="# Status\n\nDrafting the installation guide.",
            expected_version=0,
        )
        draft = manager.read_wiki(goal["id"], "status.md")
        print("Version", draft.metadata.version, draft.content)

        manager.write_wiki(
            goal_id=goal["id"],
            path="status.md",
            content="# Status\n\nReady for a Windows review.",
            expected_version=draft.metadata.version,
        )
        current = manager.read_wiki(goal["id"], "status.md")
        print("Version", current.metadata.version, current.content)

        manager.log_decision(
            decision="Wait for the Windows review before publishing.",
            reasoning="The PowerShell instructions changed.",
            user_id="alice",
        )
        decisions, _ = manager.list_decisions()
        for entry in decisions:
            print(entry.decision, entry.reasoning)
