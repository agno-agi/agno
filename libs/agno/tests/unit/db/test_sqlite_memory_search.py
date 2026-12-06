"""Regression tests for #12171: `search_content` must match a literal
substring of the memory text, as InMemoryDb does.

SqliteDb stores the memory column as JSON, so the stored text holds JSON
escapes (e.g. "Z\\u00fcrich"); both SQLite adapters used to run ILIKE on
that raw JSON text and treated `%` and `_` in the query as wildcards.
"""

import pytest

from agno.db.schemas.memory import UserMemory
from agno.db.sqlite import SqliteDb
from agno.db.sqlite.async_sqlite import AsyncSqliteDb

MEMORIES = {
    "m1": "Lives in Zürich",
    "m2": "喜欢喝绿茶",
    "m3": 'Always says "please"',
    "m4": "Edits file_a",
    "m5": "Edits fileXa",
}

# (search_content, expected memory_ids) — the matrix from #12171.
QUERIES = [
    ("Lives", ["m1"]),
    ("Zürich", ["m1"]),
    ("绿茶", ["m2"]),
    ('"please"', ["m3"]),
    ("file_a", ["m4"]),
    ("_", ["m4"]),
    ("%", []),
]


def _memories():
    return [UserMemory(memory_id=key, memory=text, user_id="u1") for key, text in MEMORIES.items()]


def _ids(rows):
    return sorted(row.memory_id for row in rows)


@pytest.mark.parametrize("query,expected", QUERIES)
def test_sqlite_search_content_matches_memory_text_literally(tmp_path, query, expected):
    db = SqliteDb(db_file=str(tmp_path / "sync.db"))
    for memory in _memories():
        db.upsert_user_memory(memory)

    assert _ids(db.get_user_memories(search_content=query)) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("query,expected", QUERIES)
async def test_async_sqlite_search_content_matches_memory_text_literally(tmp_path, query, expected):
    db = AsyncSqliteDb(db_file=str(tmp_path / "async.db"))
    # Upsert does not create the memories table on a fresh AsyncSqliteDb yet (see #11349).
    await db._get_table(table_type="memories", create_table_if_not_found=True)
    for memory in _memories():
        await db.upsert_user_memory(memory)

    assert _ids(await db.get_user_memories(search_content=query)) == expected
    await db.close()


def test_sqlite_search_content_is_case_insensitive_for_ascii(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "sync.db"))
    db.upsert_user_memory(UserMemory(memory_id="m1", memory="Lives in Zürich", user_id="u1"))

    assert _ids(db.get_user_memories(search_content="lives")) == ["m1"]
    assert _ids(db.get_user_memories(search_content="LIVES")) == ["m1"]


@pytest.mark.asyncio
async def test_async_sqlite_search_content_is_case_insensitive_for_ascii(tmp_path):
    db = AsyncSqliteDb(db_file=str(tmp_path / "async.db"))
    await db._get_table(table_type="memories", create_table_if_not_found=True)
    await db.upsert_user_memory(UserMemory(memory_id="m1", memory="Lives in Zürich", user_id="u1"))

    assert _ids(await db.get_user_memories(search_content="lives")) == ["m1"]
    assert _ids(await db.get_user_memories(search_content="LIVES")) == ["m1"]
    await db.close()


def test_sqlite_search_content_takes_backslash_literally(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "sync.db"))
    db.upsert_user_memory(UserMemory(memory_id="m1", memory=r"Path is C:\temp", user_id="u1"))

    assert _ids(db.get_user_memories(search_content=r"C:\temp")) == ["m1"]
    assert _ids(db.get_user_memories(search_content=r"C:\x")) == []


@pytest.mark.asyncio
async def test_async_sqlite_search_content_takes_backslash_literally(tmp_path):
    db = AsyncSqliteDb(db_file=str(tmp_path / "async.db"))
    await db._get_table(table_type="memories", create_table_if_not_found=True)
    await db.upsert_user_memory(UserMemory(memory_id="m1", memory=r"Path is C:\temp", user_id="u1"))

    assert _ids(await db.get_user_memories(search_content=r"C:\temp")) == ["m1"]
    assert _ids(await db.get_user_memories(search_content=r"C:\x")) == []
    await db.close()
