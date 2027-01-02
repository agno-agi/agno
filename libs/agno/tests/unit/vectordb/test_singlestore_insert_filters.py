import json
from unittest.mock import MagicMock

import pytest
from sqlalchemy.engine import create_engine

from agno.knowledge.document import Document
from agno.knowledge.embedder.base import Embedder
from agno.vectordb.singlestore import SingleStore


class FakeEmbedder(Embedder):
    def get_embedding(self, text):
        return [0.0, 1.0]

    def get_embedding_and_usage(self, text):
        return [0.0, 1.0], None

    async def async_get_embedding(self, text):
        return [0.0, 1.0]

    async def async_get_embedding_and_usage(self, text):
        return [0.0, 1.0], None


@pytest.fixture
def store_and_rows():
    db = SingleStore(
        collection="t", schema="s", db_engine=create_engine("sqlite://"), embedder=FakeEmbedder(dimensions=2)
    )
    rows: list = []
    session = MagicMock()
    session.execute.side_effect = lambda stmt, *args, **kwargs: rows.append(stmt.compile().params)
    db.Session = MagicMock()
    db.Session.begin.return_value.__enter__.return_value = session
    db._user_id_column_exists = lambda *args, **kwargs: False
    db._require_owner_column = lambda *args, **kwargs: None
    db.content_hash_exists = lambda *args, **kwargs: False
    return db, rows


def _document():
    return Document(content="hello", meta_data={"source": "web"})


@pytest.mark.parametrize("method", ["insert", "upsert"])
def test_write_stores_filters_in_metadata(store_and_rows, method):
    db, rows = store_and_rows
    getattr(db, method)("hash", [_document()], filters={"team": "a"})
    assert json.loads(rows[-1]["meta_data"]) == {"source": "web", "team": "a"}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["async_insert", "async_upsert"])
async def test_async_write_stores_filters_in_metadata(store_and_rows, method):
    db, rows = store_and_rows
    await getattr(db, method)("hash", [_document()], filters={"team": "a"})
    assert json.loads(rows[-1]["meta_data"]) == {"source": "web", "team": "a"}
