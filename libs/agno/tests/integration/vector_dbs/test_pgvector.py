import os
import uuid
from typing import Dict, List, Optional, Tuple

import pytest
from sqlalchemy import create_engine, text

from agno.knowledge.document import Document
from agno.knowledge.embedder.base import Embedder
from agno.vectordb.pgvector import PgVector

# Local Postgres with the pgvector extension. Defaults to the repo's standard
# local setup (see cookbook/scripts/run_pgvector.sh); override for other setups.
PGVECTOR_DB_URL = os.environ.get(
    "AGNO_TEST_PGVECTOR_DB_URL",
    "postgresql+psycopg://ai:ai@localhost:5532/ai",
)

VEC_MAP = {
    "x": [1.0, 0.0, 0.0, 0.0],
    "y": [0.0, 1.0, 0.0, 0.0],
    "m2": [0.6, 0.8, 0.0, 0.0],
}


class MapEmbedder(Embedder):
    """Deterministic 4-d embedder so search ranking is exact, no API calls."""

    dimensions: int = 4

    def get_embedding(self, text: str) -> List[float]:
        return list(VEC_MAP[text])

    def get_embedding_and_usage(self, text: str) -> Tuple[List[float], Optional[Dict]]:
        return list(VEC_MAP[text]), {}


@pytest.fixture
def pgvector_db():
    """PgVector against a live local Postgres; skips when it is unavailable."""
    try:
        engine = create_engine(PGVECTOR_DB_URL)
        with engine.begin() as conn:
            conn.execute(text("SELECT 1"))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    except Exception as e:
        pytest.skip(f"Postgres with pgvector not available at {PGVECTOR_DB_URL}: {e}")
    db = PgVector(
        table_name=f"test_pgvector_upsert_{uuid.uuid4().hex[:8]}",
        db_url=PGVECTOR_DB_URL,
        # Embedder is a dataclass: the 4-d override must be passed to the
        # constructor, a class-level annotation alone keeps the 1536 default.
        embedder=MapEmbedder(dimensions=4),
    )
    db.create()
    yield db
    db.drop()


@pytest.mark.integration
def test_upsert_replaces_existing_document_id(pgvector_db):
    """Regression test for #12002: upserting a Document id under a new content
    hash must replace the existing row, not insert a duplicate ghost row."""
    id1, id2 = uuid.uuid4().hex, uuid.uuid4().hex
    pgvector_db.insert(
        content_hash=uuid.uuid4().hex,
        documents=[
            Document(id=id1, name="d1", content="y", meta_data={"tag": "d1"}, embedding=list(VEC_MAP["y"])),
            Document(id=id2, name="d2", content="m2", meta_data={"tag": "d2"}, embedding=list(VEC_MAP["m2"])),
        ],
    )
    assert pgvector_db.get_count() == 2

    pgvector_db.upsert(
        content_hash=uuid.uuid4().hex,
        documents=[
            Document(id=id1, name="d1", content="x", meta_data={"tag": "d1"}, embedding=list(VEC_MAP["x"])),
        ],
    )
    assert pgvector_db.get_count() == 2

    res = pgvector_db.search(query="x", limit=10) or []
    assert len(res) == 2
    assert sorted(d.meta_data["tag"] for d in res) == ["d1", "d2"]
    # The updated content is served for id1; no stale row survives.
    assert [d.content for d in res if d.meta_data["tag"] == "d1"] == ["x"]
