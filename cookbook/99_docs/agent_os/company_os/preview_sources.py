"""Compare five readers using temporary sample files and no network calls."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.company import Goal, Source
from agno.company.sources import read_source

issues = Source(
    id="open-bugs",
    type="github",
    reference="agno-agi/agno",
    config={"kinds": ["issues"], "state": "open", "labels": ["bug"], "days": 14},
)
reports = Source(
    id="bug-reports",
    type="slack",
    reference="#bugs",
    config={"lookback_hours": 48},
)
releases = Source(
    id="agno-releases",
    type="website",
    reference="https://github.com/agno-agi/agno/releases",
)


if __name__ == "__main__":
    for source in (issues, reports, releases):
        print(f"Configured only: {source.type} {source.reference} {source.config}")

    with TemporaryDirectory() as folder:
        docs = Path(folder)
        (docs / "migration.md").write_text(
            "Rename cron_expr to cron.", encoding="utf-8"
        )
        (docs / "configuration.md").write_text(
            "Schedules use UTC by default.", encoding="utf-8"
        )
        (docs / "draft.md").write_text("Unpublished notes.", encoding="utf-8")

        guides = Source(
            id="guides",
            type="markdown",
            reference=str(docs),
            config={"paths": ["migration.md", "configuration.md"]},
        )
        checkout = Source(
            id="migration",
            type="git",
            reference=str(docs),
            config={"paths": ["migration.md"]},
        )
        documentation = Goal(
            id="sdk-docs",
            name="SDK documentation",
            objective="Document each breaking SDK change and show how to migrate.",
            sources=[releases, checkout],
        )
        print(documentation.name, [s.type for s in documentation.sources])

        # Local git Sources read the selected files directly from disk.
        for reader in (guides, checkout):
            print(reader.type, "evidence")
            for item in read_source(reader.model_dump(), run_id="preview"):
                print(item["link"], item["content_hash"][:12])
                print(item["content"])
