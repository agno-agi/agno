"""Scan revised release notes twice and propose one documentation task."""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/company.db")) as db,
    ):
        manager = CompanyManager(db)
        goal = manager.create(name="Keep the installation guide current")
        release = Path(directory) / "release.md"
        release.write_text("Setup now checks the Python version.", encoding="utf-8")
        source = manager.create_source(
            goal_id=goal["id"], type="markdown", reference=str(release)
        )

        for scan in ("first", "second"):
            if scan == "second":
                release.write_text(
                    "Setup now checks the Python version before installing dependencies.",
                    encoding="utf-8",
                )

            index = manager.browse_source(source["id"], scan)
            page = manager.browse_source(
                source["id"], scan, path=index["data"][0]["path"]
            )
            print(scan, "scan:", page["content"])

            # The release text can change while the requested work stays the same.
            task = manager.intake(
                source_id=source["id"],
                run_id=scan,
                proposal={
                    "title": "Explain the Python version check",
                    "brief": "Show readers how to fix a version mismatch.",
                    "proposal_key": "python-version-check",
                    "evidence_links": [page["link"]],
                    "evidence_hashes": {page["link"]: page["content_hash"]},
                },
            )
            print(
                "Task:", task["title"], "first seen in", task["evidence"][0]["run_id"]
            )

        backlog, _ = manager.list_tasks(status="backlog", goal_id=goal["id"])
        print("Backlog after two scans:", len(backlog))
