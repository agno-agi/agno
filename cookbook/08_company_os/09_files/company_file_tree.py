"""Find release notes in the company tree and attach one page to a task."""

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
        company = CompanyManager(db)
        files = CompanyFiles(db)
        goal = company.create(id="docs", name="Documentation")
        task = company.create_task(
            goal_id=goal["id"],
            title="Draft the changelog",
            brief="Summarize the installation changes.",
            user_id="alice",
        )

        rules = files.save_page(
            "wiki/rules.md",
            expected_version=0,
            new_text="Keep each release entry short.",
        )
        files.save_page(
            "wiki/rules.md",
            expected_version=rules["version"],
            new_text="Include one migration step.",
        )
        files.write(
            "goals/docs/research.md",
            "The installation page has the most exits.",
            expected_version=0,
        )
        draft = f"tasks/{task['id']}/draft.md"
        files.write(draft, "Installation now checks the Python version.")

        print("Folders:", files.list()["folders"])
        for match in files.search("installation")["matches"]:
            print("Found:", match["path"])

        # Files are shared, but a task receives only the pages you attach.
        updated = company.change_task_context(
            task["id"],
            add=[{"kind": "wiki", "ref": "wiki/rules.md"}],
            user_id="alice",
        )
        for item in updated["context"]:
            print("Attached:", item["ref"])
            print(files.read(item["ref"])["content"])
