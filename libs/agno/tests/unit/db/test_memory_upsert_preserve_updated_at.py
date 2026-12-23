"""Regression tests for preserving user memory timestamps on bulk upsert."""

from tempfile import TemporaryDirectory

import pytest

from agno.db.in_memory import InMemoryDb
from agno.db.json import JsonDb
from agno.db.schemas.memory import UserMemory


def _rows() -> list[UserMemory]:
    return [
        UserMemory(memory=k, memory_id=k, user_id="demo", created_at=1700000000, updated_at=t)
        for k, t in [("old", 1700000100), ("new", 1700000200)]
    ]


@pytest.mark.parametrize("backend", ["in_memory", "json"])
def test_upsert_memories_preserves_updated_at(backend: str) -> None:
    with TemporaryDirectory() as tmp:
        db = InMemoryDb() if backend == "in_memory" else JsonDb(db_path=tmp)
        db.upsert_memories(_rows(), preserve_updated_at=True)

        found = db.get_user_memories(user_id="demo", sort_by="updated_at", sort_order="desc")
        assert [(m.memory_id, m.updated_at) for m in found] == [
            ("new", 1700000200),
            ("old", 1700000100),
        ]


@pytest.mark.parametrize("backend", ["in_memory", "json"])
def test_upsert_memories_default_overwrites_updated_at(backend: str) -> None:
    with TemporaryDirectory() as tmp:
        db = InMemoryDb() if backend == "in_memory" else JsonDb(db_path=tmp)
        db.upsert_memories(_rows())

        found = db.get_user_memories(user_id="demo")
        assert all(m.updated_at > 1700000200 for m in found)
