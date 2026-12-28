"""Incremental website ingestion, including failures between the two storage commits."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.knowledge._ingest_storage import PageStorageError, page_embedder, record_failure, store_page
from agno.knowledge.content import ContentStatus
from agno.knowledge.embedder import Embedder
from agno.knowledge.ingestion import Candidate
from agno.knowledge.utils import get_agno_metadata

URL = "https://docs.example.com/agents"
TEXT = "# Agents\n\nAn agent has tools.\n\n## Code\n\n```python\nif ready:\n    agent.run()\n```"


async def _write(kb, text=TEXT, **kwargs):
    async with page_embedder(kb, sync=False) as embeddings:
        return await store_page(
            kb, source=Candidate(URL), title="Agents", text=text, extractor="httpx", embeddings=embeddings, **kwargs
        )


@pytest.mark.asyncio
async def test_page_identity_and_metadata(tmp_path, vector_db):
    db = SqliteDb(db_file=str(tmp_path / "pages.db"))
    first = Knowledge(name="first", vector_db=vector_db, content_db=db)
    second = Knowledge(name="second", vector_db=vector_db, content_db=db)
    vector_db.upsert_supported = True

    await record_failure(first, source=Candidate(URL), error="HTTP 429", user_id="a")
    rows, count = first.get_content(user_id="a")
    assert count == 1 and rows[0].status == ContentStatus.FAILED
    assert get_agno_metadata(rows[0].metadata, "content_digest") is None
    assert await _write(first, user_id="a") == "indexed"
    assert await _write(first, user_id="b") == "indexed"
    assert await _write(second, user_id="a") == "indexed"
    assert len(set(vector_db.writes)) == 3
    assert vector_db.owners == ["a", "b", "a"]

    docs = vector_db.inserted_documents
    assert len({doc.content_id for doc in docs}) == 3
    assert docs[0].content_id == rows[0].id
    assert all(doc.meta_data["url"] == URL and f"Source: {URL}" in doc.content for doc in docs)
    assert docs[0].meta_data["linked_to"] == "first" and docs[-1].meta_data["linked_to"] == "second"
    assert "\n    agent.run()" in docs[1].content

    row = db.get_knowledge_content(rows[0].id, user_id="a")
    row.metadata["project"] = "tools"
    db.upsert_knowledge_content(row)
    await record_failure(first, source=Candidate(URL), error="timeout", user_id="a")
    stale = first.get_content_by_id(row.id, user_id="a")
    assert stale.status == ContentStatus.COMPLETED
    assert get_agno_metadata(stale.metadata, "content_digest") == get_agno_metadata(row.metadata, "content_digest")
    assert get_agno_metadata(stale.metadata, "last_error") == "timeout"
    assert await _write(first, user_id="a") == "skipped"
    assert get_agno_metadata(first.get_content_by_id(row.id, user_id="a").metadata, "last_error") is None
    with pytest.raises(PageStorageError, match="cannot safely replace"):
        await _write(first, "Version two", user_id="a")
    assert first.get_content_by_id(row.id, user_id="a").metadata["project"] == "tools"
    assert not vector_db.upserted_documents
    assert len(vector_db.writes) == 3


@pytest.mark.asyncio
async def test_insert_only_preserves_previous_chunks(tmp_path, vector_db):
    kb = Knowledge(vector_db=vector_db, content_db=SqliteDb(db_file=str(tmp_path / "pages.db")))
    assert await _write(kb, "long line " * 1200) == "indexed"
    assert all(len(doc.content) <= 4000 for doc in vector_db.inserted_documents)
    assert len(vector_db.inserted_documents) >= 3
    with pytest.raises(PageStorageError, match="cannot safely replace"):
        await _write(kb, "changed")
    assert len(vector_db.writes) == 1


@pytest.mark.asyncio
async def test_chunk_limit_precedes_embedding(tmp_path, vector_db):
    kb = Knowledge(vector_db=vector_db, content_db=SqliteDb(db_file=str(tmp_path / "pages.db")))
    with pytest.raises(PageStorageError, match="chunk limit"):
        await _write(kb, "a" * 140000)
    with pytest.raises(PageStorageError, match="no indexable"):
        await _write(kb, "# Just a title")
    assert not vector_db.writes


class _Embedder(Embedder):
    async def async_get_embedding_and_usage(self, text):
        return ([] if "broken" in text else [1.0, 0.0]), None


@pytest.mark.asyncio
async def test_lance_page_merge_uses_destination_schema(tmp_path, monkeypatch):
    pytest.importorskip("lancedb")
    from agno.vectordb.lancedb import LanceDb

    vectors = LanceDb(uri=str(tmp_path / "vectors"), table_name="docs", embedder=_Embedder(dimensions=2))
    kb = Knowledge(vector_db=vectors, content_db=SqliteDb(db_file=str(tmp_path / "pages.db")))
    builder = type(vectors.table.merge_insert("id"))
    execute = builder.execute

    def strict_merge(self, source):
        # Older LanceDB releases require an exact schema match, even on the first write.
        assert source.schema == vectors.table.schema
        return execute(self, source)

    monkeypatch.setattr(builder, "execute", strict_merge)
    assert await _write(kb) == "indexed"
    assert await _write(kb, "Private", user_id="alice") == "indexed"
    assert await _write(kb, "Updated") == "updated"
    assert sorted(
        json.loads(row["payload"])["content"].splitlines()[-1] for row in vectors.table.to_arrow().to_pylist()
    ) == ["Private", "Updated"]


@pytest.mark.asyncio
async def test_lance_failed_refresh_and_interrupted_catalog_commit(tmp_path):
    pytest.importorskip("lancedb")
    from agno.vectordb.lancedb import LanceDb

    vectors = LanceDb(uri=str(tmp_path / "vectors"), table_name="docs", embedder=_Embedder(dimensions=2))
    kb = Knowledge(vector_db=vectors, content_db=SqliteDb(db_file=str(tmp_path / "pages.db")))

    def contents():
        return sorted(json.loads(row["payload"])["content"] for row in vectors.table.to_arrow().to_pylist())

    assert await _write(kb) == "indexed"
    assert await _write(kb, "other", user_id="other") == "indexed"
    before = contents()
    with pytest.raises(PageStorageError, match="embedding"):
        await _write(kb, TEXT + "\n\n## Bad\n\nbroken")
    assert contents() == before
    assert await _write(kb) == "skipped"

    # The vector commit succeeded but the catalog still has the old digest.
    with patch.object(kb, "_ainsert_contents_db", side_effect=RuntimeError("interrupted")):
        with pytest.raises(RuntimeError, match="interrupted"):
            await _write(kb, "changed")
    assert len(contents()) == 2
    assert await _write(kb) == "updated"
    assert contents() == before


@pytest.mark.parametrize("provider", ["openai", "openai_like", "azure"])
def test_sync_calls_do_not_share_loop_bound_clients(vector_db, provider):
    pytest.importorskip("openai")
    from agno.knowledge.embedder.azure_openai import AzureOpenAIEmbedder
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.embedder.openai_like import OpenAILikeEmbedder

    cls = {"openai": OpenAIEmbedder, "openai_like": OpenAILikeEmbedder, "azure": AzureOpenAIEmbedder}[provider]
    vector_db.embedder = cls(api_key="unused")
    factory = "azure_openai.AsyncAzureOpenAIClient" if provider == "azure" else "openai.AsyncOpenAI"
    kb = Knowledge(vector_db=vector_db)

    async def use_client():
        async with page_embedder(kb, sync=True) as embeddings:
            assert not embeddings.sync
            assert embeddings.embedder.enable_batch
            return embeddings.embedder.aclient

    with patch("agno.knowledge.embedder." + factory, side_effect=lambda **kwargs: SimpleNamespace(close=AsyncMock())):
        first = asyncio.run(use_client())
        # A search between runs creates a cached client, not a user-supplied gateway.
        if provider != "azure":
            with patch("agno.knowledge.embedder.openai.OpenAIClient"):
                cached = vector_db.embedder.client
        second = asyncio.run(use_client())
        if provider != "azure":
            assert vector_db.embedder.client is cached
    assert first is not second and vector_db.embedder.async_client is None
    first.close.assert_awaited_once()
    second.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancellation_during_publication_finishes_current_page(tmp_path, vector_db):
    from threading import Event

    started, release = Event(), Event()

    def publish(*args, **kwargs):
        started.set()
        assert release.wait(5)

    vector_db._replace_ingested_page = publish
    vector_db.embedder = _Embedder(dimensions=2)
    vector_db.dimensions = 2
    kb = Knowledge(content_db=SqliteDb(db_file=str(tmp_path / "test.db")), vector_db=vector_db)
    task = asyncio.create_task(_write(kb))
    assert await asyncio.to_thread(started.wait, 5)
    task.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert kb.get_content()[0][0].status == ContentStatus.COMPLETED
