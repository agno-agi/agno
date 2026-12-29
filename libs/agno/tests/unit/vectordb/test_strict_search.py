"""An unavailable store must count as an evaluation error, never as a search with no hits."""

import ast
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest

import agno.vectordb
from agno.eval import SearchCase, SearchEval
from agno.eval.metrics import ErrorRate, HitRate
from agno.knowledge.document import Document
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.lightrag import LightRag
from agno.vectordb.search import SearchType

from .conftest import DeterministicEmbedder

ADAPTERS = sorted(
    path for path in Path(agno.vectordb.__file__).parent.glob("*/*.py") if path.name not in ("__init__.py", "index.py")
)


def evaluate(db):
    return SearchEval(
        knowledge=Knowledge(vector_db=db),
        cases=[SearchCase("returns", "returns-policy")],
        metrics=[HitRate(5), ErrorRate(0)],
    ).run()


def hidden_failures(path):
    """Lines where a search catches an exception and returns an empty result with no strict_search check."""
    for method in ast.walk(ast.parse(path.read_text())):
        if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if "search" not in method.name or "search_index" in method.name:
            continue
        for handler in ast.walk(method):
            if not isinstance(handler, ast.ExceptHandler):
                continue
            last = handler.body[-1]
            returns_empty = isinstance(last, ast.Return) and (
                last.value is None or ast.unparse(last.value) in ("[]", "None")
            )
            if returns_empty and not any(isinstance(node, ast.Raise) for node in ast.walk(handler)):
                yield handler.lineno


@pytest.mark.parametrize("path", ADAPTERS, ids=lambda path: path.stem)
def test_adapters_do_not_hide_search_failures(path):
    assert list(hidden_failures(path)) == []


@pytest.mark.parametrize("mode", [SearchType.vector, SearchType.keyword, SearchType.hybrid])
def test_chroma_outage_is_an_evaluation_error(mode, tmp_path):
    pytest.importorskip("chromadb")
    from agno.vectordb.chroma import ChromaDb

    db = ChromaDb(
        collection="strict_search",
        path=str(tmp_path),
        persistent_client=True,
        embedder=DeterministicEmbedder(),
        search_type=mode,
    )
    db.create()
    db.insert("hash", [Document(id="1", name="returns", content="returns policy", content_id="returns-policy")])
    assert evaluate(db).status == "PASS"

    offline = MagicMock()
    offline.query.side_effect = offline.get.side_effect = ConnectionError("offline")
    with patch.object(db, "_all_owner_collections", return_value=[offline]):
        report = evaluate(db)
        assert report.status == "ERROR" and report.results[0].error == "ConnectionError"
        if mode != SearchType.vector:
            # Outside an evaluation these modes still degrade to an empty result.
            assert db.search("returns") == []

    with patch.object(db, "_get_or_create_collection", side_effect=ConnectionError("offline")):
        assert evaluate(db).results[0].error == "ConnectionError"
        assert db.search("returns") == []


def test_missing_query_embedding_is_an_evaluation_error(tmp_path):
    pytest.importorskip("chromadb")
    from agno.vectordb.chroma import ChromaDb

    db = ChromaDb(collection="strict_embedding", path=str(tmp_path), embedder=DeterministicEmbedder())
    db.create()
    with patch.object(db.embedder, "get_embedding", return_value=None):
        assert evaluate(db).results[0].error == "RuntimeError"
        assert db.search("returns") == []


def test_lightrag_outage_is_an_evaluation_error():
    db = LightRag()
    with patch("httpx.AsyncClient.post", side_effect=httpx.ConnectError("offline")):
        assert evaluate(db).results[0].error == "ConnectError"
        assert db.search("returns") == []
