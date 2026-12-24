"""Keep a reviewer's changes when two people edit the same wiki page."""

import asyncio
from tempfile import TemporaryDirectory

from agno.company import AsyncCompanyManager
from agno.db.sqlite import AsyncSqliteDb
from agno.fs.errors import VersionConflictError


async def main() -> None:
    with TemporaryDirectory() as directory:
        db = AsyncSqliteDb(db_file=f"{directory}/company.db")
        try:
            manager = AsyncCompanyManager(db)
            goal = await manager.create(name="Documentation", user_id="alice")
            goal_id = goal["id"]
            await manager.write_wiki(
                goal_id=goal_id,
                path="status.md",
                content="Linux checked.",
                expected_version=0,
            )
            draft = await manager.read_wiki(goal_id, "status.md")

            # A reviewer saves another result while Alice is editing.
            await manager.write_wiki(
                goal_id=goal_id,
                path="status.md",
                content=draft.content + " Windows checked.",
                expected_version=draft.metadata.version,
            )
            try:
                await manager.write_wiki(
                    goal_id=goal_id,
                    path="status.md",
                    content=draft.content + " macOS checked.",
                    expected_version=draft.metadata.version,
                )
            except VersionConflictError:
                latest = await manager.read_wiki(goal_id, "status.md")
                print("Newer review found:", latest.content)
                await manager.write_wiki(
                    goal_id=goal_id,
                    path="status.md",
                    content=latest.content + " macOS checked.",
                    expected_version=latest.metadata.version,
                )

            result = await manager.read_wiki(goal_id, "status.md")
            print("Version", result.metadata.version, result.content)
        finally:
            await db.close()


if __name__ == "__main__":
    asyncio.run(main())
