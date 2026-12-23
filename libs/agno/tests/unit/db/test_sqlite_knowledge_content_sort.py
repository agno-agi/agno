"""Regression tests for sorting knowledge contents in SQLite backends."""

import asyncio

import pytest

from agno.db.schemas.knowledge import KnowledgeRow
from agno.db.sqlite import SqliteDb
from agno.db.sqlite.async_sqlite import AsyncSqliteDb


def _seed_sync(db: SqliteDb) -> None:
    for name in ["Zulu", "Alpha", "Mike"]:
        db.upsert_knowledge_content(KnowledgeRow(id=name, name=name, description="example"))


async def _seed_async(db: AsyncSqliteDb) -> None:
    for name in ["Zulu", "Alpha", "Mike"]:
        await db.upsert_knowledge_content(KnowledgeRow(id=name, name=name, description="example"))


@pytest.mark.parametrize(
    ("sort_order", "expected"),
    [("asc", ["Alpha", "Mike"]), ("desc", ["Zulu", "Mike"])],
)
def test_sqlite_db_get_knowledge_contents_sort_by_name(sort_order: str, expected: list[str]) -> None:
    db = SqliteDb(db_url="sqlite:///:memory:")
    _seed_sync(db)

    rows, total = db.get_knowledge_contents(sort_by="name", sort_order=sort_order, page=1, limit=2)

    assert total == 3
    assert [row.name for row in rows] == expected


@pytest.mark.parametrize(
    ("sort_order", "expected"),
    [("asc", ["Alpha", "Mike"]), ("desc", ["Zulu", "Mike"])],
)
def test_async_sqlite_db_get_knowledge_contents_sort_by_name(sort_order: str, expected: list[str]) -> None:
    async def run() -> tuple[list[str], int]:
        db = AsyncSqliteDb(db_url="sqlite+aiosqlite:///:memory:")
        await _seed_async(db)
        rows, total = await db.get_knowledge_contents(sort_by="name", sort_order=sort_order, page=1, limit=2)
        return [row.name for row in rows], total

    names, total = asyncio.run(run())
    assert total == 3
    assert names == expected
