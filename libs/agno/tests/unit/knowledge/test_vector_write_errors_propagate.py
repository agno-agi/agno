"""A failed vector write must reach the caller of a synchronous or async insert."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from agno.exceptions import EmbeddingError
from agno.knowledge.content import Content, ContentStatus
from agno.knowledge.document import Document
from agno.knowledge.knowledge import Knowledge


def make_knowledge(max_embedding_retries: int = 0) -> Knowledge:
    vector_db = MagicMock()
    vector_db.embedder = None
    vector_db.upsert_available.return_value = True
    knowledge = Knowledge(vector_db=vector_db, content_db=None)
    knowledge.max_embedding_retries = max_embedding_retries
    knowledge.embedding_retry_backoff = 0.0
    return knowledge


def make_documents() -> list:
    return [Document(content="the quarterly report")]


class TestSyncWriteErrorsReachTheCaller:
    @pytest.mark.parametrize("use_upsert", [True, False])
    def test_store_error_is_raised_after_the_row_is_marked_failed(self, use_upsert):
        knowledge = make_knowledge()
        writer = knowledge.vector_db.upsert if use_upsert else knowledge.vector_db.insert
        writer.side_effect = OSError("vector store unavailable")
        content = Content(id="c1", content_hash="h1")

        with pytest.raises(OSError, match="vector store unavailable"):
            knowledge._handle_vector_db_insert(content, make_documents(), use_upsert)

        assert content.status == ContentStatus.FAILED
        assert writer.call_count == 1

    def test_exhausted_embedding_error_is_raised(self):
        knowledge = make_knowledge()
        knowledge.vector_db.upsert.side_effect = EmbeddingError(
            "rate limit reached", status_code=429, model_id="text-embedding-3-small"
        )
        content = Content(id="c2", content_hash="h2")

        with pytest.raises(EmbeddingError):
            knowledge._handle_vector_db_insert(content, make_documents(), True)

        assert content.status == ContentStatus.FAILED

    def test_successful_write_still_returns_none(self):
        knowledge = make_knowledge()
        content = Content(id="c3", content_hash="h3")

        assert knowledge._handle_vector_db_insert(content, make_documents(), True) is None
        assert content.status == ContentStatus.COMPLETED


class TestAsyncWriteErrorsReachTheCaller:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("use_upsert", [True, False])
    async def test_store_error_is_raised_after_the_row_is_marked_failed(self, use_upsert):
        knowledge = make_knowledge()
        writer = knowledge.vector_db.async_upsert if use_upsert else knowledge.vector_db.async_insert
        writer.side_effect = OSError("vector store unavailable")
        content = Content(id="c4", content_hash="h4")

        with pytest.raises(OSError, match="vector store unavailable"):
            await knowledge._ahandle_vector_db_insert(content, make_documents(), use_upsert)

        assert content.status == ContentStatus.FAILED
        assert writer.call_count == 1

    @pytest.mark.asyncio
    async def test_exhausted_embedding_error_is_raised(self):
        knowledge = make_knowledge()
        knowledge.vector_db.async_upsert.side_effect = EmbeddingError(
            "rate limit reached", status_code=429, model_id="text-embedding-3-small"
        )
        content = Content(id="c5", content_hash="h5")

        with pytest.raises(EmbeddingError):
            await knowledge._ahandle_vector_db_insert(content, make_documents(), True)

        assert content.status == ContentStatus.FAILED

    @pytest.mark.asyncio
    async def test_successful_write_still_returns_none(self):
        knowledge = make_knowledge()
        knowledge.vector_db.async_upsert = AsyncMock()
        content = Content(id="c6", content_hash="h6")

        assert await knowledge._ahandle_vector_db_insert(content, make_documents(), True) is None
        assert content.status == ContentStatus.COMPLETED
