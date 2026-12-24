"""Shared wiki versions and decisions across SQLite managers."""

import pytest

from agno.company import AsyncCompanyManager, CompanyManager
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.fs.errors import VersionConflictError


@pytest.mark.asyncio
async def test_goal_page_version_and_decisions_survive_a_change_of_manager(tmp_path):
    path = str(tmp_path / "company.db")
    db = SqliteDb(db_file=path)
    manager = CompanyManager(db)
    try:
        goal_id = manager.create(name="Documentation", user_id="alice")["id"]
        assert manager.list_wiki(goal_id) == ([], 0)
        assert manager.list_wiki() == ([], 0)
        manager.write_wiki(goal_id=goal_id, path="status.md", content="Draft", expected_version=0)
        page = manager.read_wiki(goal_id, "status.md")
        assert page.metadata.version == 1
        manager.log_decision(decision="Get a review", reasoning="New commands", user_id="alice")
    finally:
        db.close()

    async_db = AsyncSqliteDb(db_file=path)
    other = AsyncCompanyManager(async_db)
    try:
        await other.write_wiki(
            goal_id=goal_id, path="status.md", content="Approved", expected_version=page.metadata.version
        )
        with pytest.raises(VersionConflictError):
            await other.write_wiki(
                goal_id=goal_id, path="status.md", content="Stale", expected_version=page.metadata.version
            )
        current = await other.read_wiki(goal_id, "status.md")
        assert current.content == "Approved"
        assert current.metadata.version == 2
        assert (await other.list_wiki(goal_id))[1] == 1
        assert (await other.list_wiki())[1] == 0
        entries, total = await other.list_decisions()
        assert total == 1
        assert entries[0].decision == "Get a review"
        await other.log_decision(decision="Publish", reasoning="Reviewed", user_id="alice")
        assert (await other.list_decisions())[1] == 2
    finally:
        await async_db.close()
