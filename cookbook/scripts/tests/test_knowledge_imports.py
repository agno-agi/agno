"""Exercise Knowledge example setup and cleanup without contacting any providers."""

from __future__ import annotations

import ast
import runpy
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).parents[2] / "07_knowledge"
ISOLATION = ROOT / "04_advanced/07_per_user_isolation"
ARCHIVE = ROOT / "09_archive/vector_dbs"
ASYNC_EXAMPLES = [
    *sorted(ISOLATION.glob("*_db.py")),
    *sorted((ROOT / "02_building_blocks").glob("1[123]_*.py")),
]
PIXELTABLE = ROOT / "05_integrations/rag/local_rag_langchain_pixeltable.py"
ELASTIC = ROOT / "09_archive/filters/filtering_elasticsearch.py"
COUCHBASE = ARCHIVE / "couchbase_db.py"
WEAVIATE = ARCHIVE / "weaviate_db_upsert.py"
QDRANT = ARCHIVE / "qdrant_db_offline_mode.py"
CHROMA = ARCHIVE / "chroma_db_batch_size_limit.py"
EXAMPLES = [*ASYNC_EXAMPLES, PIXELTABLE, ELASTIC, COUCHBASE, WEAVIATE, QDRANT, CHROMA]


@pytest.fixture
def providers(path, monkeypatch, tmp_path):
    """Stand in for Agno and optional SDKs, including imports inside main guards."""
    monkeypatch.chdir(tmp_path)
    modules = {}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            names = [node.module]
        elif isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        else:
            continue
        for name in names:
            if name.split(".")[0] not in {"asyncio", "os", "pathlib", "typing", "uuid"}:
                modules[name] = MagicMock(name=name)
    with patch.dict(sys.modules, modules):
        yield modules


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_import_does_no_work(path, providers, capsys):
    runpy.run_path(str(path))
    for module in providers.values():
        assert not module.method_calls
        assert not module.called
    assert not capsys.readouterr().out


class DemoFailure(Exception):
    pass


def fail_run(coroutine):
    # Trigger finally without executing any model calls.
    coroutine.close()
    raise DemoFailure


def vector_store(providers):
    """Return the constructor call for the database passed to Knowledge."""
    db = providers["agno.knowledge.knowledge"].Knowledge.call_args.kwargs["vector_db"]
    for name, module in providers.items():
        if not name.startswith("agno.vectordb."):
            continue
        for method, _, kwargs in reversed(module.method_calls):
            if "." not in method and getattr(module, method).return_value is db:
                return db, kwargs
    pytest.fail("No vector database passed to Knowledge")


@pytest.mark.parametrize(
    "path", [*ASYNC_EXAMPLES, ELASTIC, COUCHBASE, WEAVIATE], ids=lambda p: p.stem
)
def test_isolated_storage_on_two_failed_runs(path, providers):
    knowledge = providers["agno.knowledge.knowledge"].Knowledge.return_value
    knowledge.insert.side_effect = DemoFailure
    knowledge.insert_many.side_effect = DemoFailure
    names = []
    for _ in range(2):
        with patch("asyncio.run", side_effect=fail_run), pytest.raises(DemoFailure):
            runpy.run_path(str(path), run_name="__main__")
        db, kwargs = vector_store(providers)
        assert not kwargs.get("overwrite")
        keys = {
            "namespace",
            "table_name",
            "collection",
            "collection_name",
            "index_name",
        }
        [key] = keys.intersection(kwargs)
        names.append(kwargs[key])
        if path.name == "pinecone_db.py":
            db.delete.assert_called_once_with(namespace=kwargs["namespace"])
            db.drop.assert_not_called()
        elif path.name == "upstash_db.py":
            db.drop_namespace.assert_called_once_with(namespace=kwargs["namespace"])
            db.delete.assert_not_called()
            db.drop.assert_not_called()
        else:
            db.drop.assert_called_once_with()
            db.delete.assert_not_called()
        if path.name == "couchbase_db.py":
            index = providers[
                "couchbase.management.search"
            ].SearchIndex.call_args.kwargs
            assert kwargs["collection_name"] in index["name"]
            [mapping] = index["params"]["mapping"]["types"]
            assert mapping == f"{kwargs['scope_name']}.{kwargs['collection_name']}"
            db.scope.search_indexes.return_value.drop_index.assert_called_once_with(
                db.search_index_name
            )
        db.reset_mock()
    assert names[0] and names[0] != names[1]


@pytest.mark.parametrize("path", [PIXELTABLE], ids=lambda p: p.stem)
def test_pixeltable_drops_only_its_generated_table(path, providers):
    store = providers["langchain_pixeltable"].PixeltableVectorStore
    store.return_value.add_documents.side_effect = DemoFailure
    drop = providers["pixeltable"].drop_table
    tables = []
    for _ in range(2):
        with pytest.raises(DemoFailure):
            runpy.run_path(str(path), run_name="__main__")
        table = store.call_args.kwargs["table_name"]
        drop.assert_called_once_with(table, if_not_exists="ignore")
        tables.append(table)
        drop.reset_mock()
    assert tables[0] and tables[0] != tables[1]


@pytest.mark.parametrize("path", [QDRANT, CHROMA], ids=lambda p: p.stem)
def test_in_memory_examples_leave_local_data_alone(path, providers):
    if path == CHROMA:
        db = providers["agno.vectordb.chroma"].ChromaDb
        db.return_value.get_count.return_value = 6000
    else:
        db = providers["agno.vectordb.qdrant"].Qdrant
    with patch("builtins.input", return_value="y"), patch("shutil.rmtree") as remove:
        runpy.run_path(str(path), run_name="__main__")
        remove.assert_not_called()
    if path == CHROMA:
        assert db.call_args.kwargs["persistent_client"] is False
    else:
        assert db.call_count == 2
        assert all(c.kwargs["location"] == ":memory:" for c in db.call_args_list)
    db.return_value.drop.assert_not_called()
