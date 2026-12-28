"""Exercise Knowledge example setup and cleanup without contacting any providers."""

from __future__ import annotations

import ast
import runpy
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

ROOT = Path(__file__).parents[2] / "11_knowledge"
ISOLATION = ROOT / "04_advanced/per_user_isolation"
ARCHIVE = ROOT / "09_archive/vector_dbs"
ASYNC_EXAMPLES = [
    *sorted(ISOLATION.glob("*_db.py")),
    ROOT / "02_building_blocks/recency_boost.py",
    ROOT / "02_building_blocks/hyde_query_transformer.py",
    ROOT / "02_building_blocks/hyde_with_hybrid_search.py",
]
PIXELTABLE = ROOT / "05_integrations/rag/local_rag_langchain_pixeltable.py"
ELASTIC = ROOT / "09_archive/filters/filtering_elasticsearch.py"
COUCHBASE = ARCHIVE / "couchbase_db.py"
WEAVIATE = ARCHIVE / "weaviate_db_upsert.py"
QDRANT = ARCHIVE / "qdrant_db_offline_mode.py"
CHROMA = ARCHIVE / "chroma_db_batch_size_limit.py"
GETTING_STARTED = ROOT / "01_getting_started"
VECTOR_DBS = ROOT / "05_integrations/vector_dbs"
RAG = ROOT / "05_integrations/rag"
PINECONE = VECTOR_DBS / "managed_stores.py"
SCYLLA = VECTOR_DBS / "scylladb_search.py"
BUILDING_BLOCKS = ROOT / "02_building_blocks"
PRODUCTION = ROOT / "03_production"
ADVANCED = ROOT / "04_advanced"
CLOUD = ROOT / "05_integrations/cloud"
DOCS = ROOT / "06_docs_knowledge"
EXAMPLES = [
    *sorted(path for path in ROOT.rglob("*.py") if "09_archive" not in path.parts),
    ELASTIC,
    COUCHBASE,
    WEAVIATE,
    QDRANT,
    CHROMA,
]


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
            if name.split(".")[0] not in {
                "argparse",
                "asyncio",
                "os",
                "pathlib",
                "re",
                "tempfile",
                "typing",
                "uuid",
            }:
                modules[name] = MagicMock(name=name)
    with patch.dict(sys.modules, modules):
        yield modules


def test_chunk_size_keeps_the_brewing_time_with_the_heading(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    runpy.run_path(str(ROOT / "00_quickstart/inspect_passages.py"), run_name="__main__")
    short, longer = capsys.readouterr().out.split("target size of 300")
    assert "Cold Brew" in short and "12-24 hours" not in short
    assert "Cold Brew" in longer and "12-24 hours" in longer
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_import_does_no_work(path, providers, capsys, monkeypatch):
    monkeypatch.delenv("DB_URL", raising=False)
    monkeypatch.delenv("DOCS_URL", raising=False)
    with patch("os.getenv") as getenv:
        runpy.run_path(str(path))
        if "09_archive" not in path.parts:
            getenv.assert_not_called()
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
    "path",
    [VECTOR_DBS / "qdrant_comparison.py", VECTOR_DBS / "pgvector_comparison.py"],
    ids=lambda p: p.stem,
)
def test_comparison_reranks_only_hybrid_search(path, providers, monkeypatch):
    knowledge = providers["agno.knowledge.knowledge"].Knowledge
    monkeypatch.delenv("COHERE_API_KEY", raising=False)
    with pytest.raises(KeyError, match="COHERE_API_KEY"):
        runpy.run_path(str(path), run_name="__main__")
    knowledge.assert_not_called()

    monkeypatch.setenv("COHERE_API_KEY", "offline")
    knowledge.return_value.search.return_value = [MagicMock(reranking_score=0.9)]
    runpy.run_path(str(path), run_name="__main__")
    reranker = providers["agno.knowledge.reranker.cohere"].CohereReranker
    reranker.assert_called_once_with(api_key="offline")
    vector, hybrid = knowledge.call_args_list
    assert vector.kwargs["reranker"] is None
    assert hybrid.kwargs["reranker"] is reranker.return_value


PGVECTOR_LESSONS = [
    BUILDING_BLOCKS / "filtering.py",
    BUILDING_BLOCKS / "hyde_query_transformer.py",
    BUILDING_BLOCKS / "hyde_with_hybrid_search.py",
]


@pytest.mark.parametrize("path", PGVECTOR_LESSONS, ids=lambda p: p.stem)
def test_existing_knowledge_table_is_left_untouched(path, providers):
    db = providers["agno.vectordb.pgvector"].PgVector.return_value
    db.exists.return_value = True
    with pytest.raises(SystemExit, match="already exists"):
        runpy.run_path(str(path), run_name="__main__")
    providers["agno.knowledge.knowledge"].Knowledge.assert_not_called()
    db.create.assert_not_called()
    db.drop.assert_not_called()


@pytest.mark.parametrize(
    "path",
    [
        *ASYNC_EXAMPLES,
        ELASTIC,
        COUCHBASE,
        WEAVIATE,
        PINECONE,
        SCYLLA,
        VECTOR_DBS / "qdrant_comparison.py",
        VECTOR_DBS / "pgvector_comparison.py",
        BUILDING_BLOCKS / "filtering.py",
        BUILDING_BLOCKS / "mmr_with_pgvector.py",
        BUILDING_BLOCKS / "mmr_with_elasticsearch.py",
    ],
    ids=lambda p: p.stem,
)
def test_isolated_storage_on_two_failed_runs(path, providers, monkeypatch):
    if path in PGVECTOR_LESSONS:
        providers[
            "agno.vectordb.pgvector"
        ].PgVector.return_value.exists.return_value = False
    if path.name == "singlestore_db.py":
        for key in ("DATABASE", "USERNAME", "PASSWORD", "HOST"):
            monkeypatch.setenv(f"SINGLESTORE_{key}", "offline")
        monkeypatch.setenv("SINGLESTORE_PORT", "3306")
    monkeypatch.setenv("PINECONE_API_KEY", "offline")
    monkeypatch.setenv("COHERE_API_KEY", "offline")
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
        if path.name == "pinecone_db.py" or path == PINECONE:
            db.delete.assert_called_once_with(namespace=kwargs["namespace"])
            db.drop.assert_not_called()
        elif path.name == "upstash_db.py":
            db.drop_namespace.assert_called_once_with(namespace=kwargs["namespace"])
            db.delete.assert_not_called()
            db.drop.assert_not_called()
        else:
            db.drop.assert_called_once_with()
            db.delete.assert_not_called()
        if path == PINECONE:
            assert kwargs["dimension"] == 1536 and kwargs["spec"]["serverless"]
        if path == SCYLLA:
            cluster = providers["cassandra.cluster"].Cluster.return_value
            cluster.shutdown.assert_called_once_with()
            cluster.reset_mock()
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


@pytest.mark.parametrize(
    "path",
    [GETTING_STARTED / "basic_rag.py", GETTING_STARTED / "agentic_rag.py"],
    ids=lambda p: p.stem,
)
def test_empty_coffee_index_stops_before_the_agent(path, providers):
    store = providers["agno.vectordb.qdrant"].Qdrant.return_value
    store.get_count.return_value = 0
    with pytest.raises(SystemExit, match="guide was not indexed"):
        runpy.run_path(str(path), run_name="__main__")
    providers["agno.agent"].Agent.assert_not_called()


@pytest.mark.parametrize(
    "path", sorted(GETTING_STARTED.glob("*.py")), ids=lambda p: p.stem
)
def test_getting_started_sources_and_retrieval_modes(path, providers):
    knowledge = providers["agno.knowledge.knowledge"].Knowledge.return_value
    agent = providers["agno.agent"].Agent
    knowledge.ainsert = AsyncMock()
    agent.return_value.aprint_response = AsyncMock()
    runpy.run_path(str(path), run_name="__main__")
    config = agent.call_args.kwargs
    assert config["knowledge"] is knowledge
    if path.name == "gemini_knowledge.py":
        db, options = vector_store(providers)
        assert not options.get("persistent_client")
        assert (
            options["search_type"]
            is providers["agno.vectordb.search"].SearchType.hybrid
        )
        assert (
            options["embedder"]
            is providers["agno.knowledge.embedder.google"].GeminiEmbedder.return_value
        )
        assert config["model"] is providers["agno.models.google"].Gemini.return_value
        assert config["search_knowledge"] is True
        assert "AgentOS" in knowledge.insert.call_args.kwargs["text_content"]
        db.get_count.assert_called_once_with()
        agent.return_value.print_response.assert_called_once()
        return
    db = providers["agno.vectordb.qdrant"].Qdrant.call_args.kwargs
    if path.name == "website_per_page.py":
        assert db["url"] == "http://localhost:6333"
        knowledge.ainsert.assert_awaited_once()
        agent.return_value.aprint_response.assert_awaited_once()
        return

    assert db["location"] == ":memory:"
    source = Path(knowledge.insert.call_args_list[0].kwargs["path"])
    assert source.is_file() and "Cold Brew" in source.read_text(encoding="utf-8")
    agent.return_value.print_response.assert_called_once()
    if path.name == "loading_content.py":
        assert knowledge.insert.call_count == 4
        knowledge.insert_many.assert_called_once()
    else:
        basic = path.name == "basic_rag.py"
        assert config.get("add_knowledge_to_context", False) is basic
        assert config["search_knowledge"] is not basic


@pytest.mark.parametrize(
    "path", [RAG / "agentic_rag_with_lightrag.py"], ids=lambda p: p.stem
)
def test_lightrag_separates_upload_from_search(path, providers):
    knowledge = providers["agno.knowledge.knowledge"].Knowledge.return_value
    knowledge.ainsert = AsyncMock()
    answer = AsyncMock()
    providers["agno.agent"].Agent.return_value.aprint_response = answer
    with patch.object(sys, "argv", [str(path), "--upload"]):
        runpy.run_path(str(path), run_name="__main__")
    knowledge.ainsert.assert_awaited_once()
    answer.assert_not_awaited()
    with patch.object(sys, "argv", [str(path)]):
        runpy.run_path(str(path), run_name="__main__")
    knowledge.ainsert.assert_awaited_once()
    answer.assert_awaited_once()


@pytest.mark.parametrize(
    "path", [RAG / "local_rag_langchain_qdrant.py"], ids=lambda p: p.stem
)
def test_langchain_wraps_in_memory_store(path, providers):
    runpy.run_path(str(path), run_name="__main__")
    store = providers["langchain_qdrant"].QdrantVectorStore.from_texts
    assert store.call_args.kwargs["location"] == ":memory:"
    store.return_value.client.close.assert_called_once_with()
    knowledge = providers["agno.knowledge.knowledge"].Knowledge
    assert (
        providers["agno.agent"].Agent.call_args.kwargs["knowledge"]
        is knowledge.return_value
    )
    wrapper = providers["agno.vectordb.langchaindb"].LangChainVectorDb
    assert knowledge.call_args.kwargs["vector_db"] is wrapper.return_value


@pytest.mark.parametrize(
    "path", [RAG / "agentic_rag_infinity_reranker.py"], ids=lambda p: p.stem
)
def test_infinity_does_not_claim_success_when_scoring_fails(path, providers):
    knowledge = providers["agno.knowledge.knowledge"].Knowledge.return_value
    knowledge.search.return_value = [MagicMock(reranking_score=None)]
    with pytest.raises(RuntimeError, match="No reranking scores"):
        runpy.run_path(str(path), run_name="__main__")
    providers["agno.agent"].Agent.assert_not_called()


@pytest.mark.parametrize(
    "path",
    [PRODUCTION / "tenant_agent_os.py", PRODUCTION / "multi_tenant.py"],
    ids=lambda p: p.stem,
)
def test_separate_views_of_shared_collection(path, providers):
    if path.name == "tenant_agent_os.py":
        app = runpy.run_path(str(path))["app"]
        app()
    else:
        runpy.run_path(str(path), run_name="__main__")
    knowledge = providers["agno.knowledge.knowledge"].Knowledge
    first, second = (call.kwargs for call in knowledge.call_args_list)
    assert first["vector_db"] is second["vector_db"]
    assert first["name"] != second["name"]
    assert first["isolate_vector_search"] and second["isolate_vector_search"]


@pytest.mark.parametrize(
    "path", [PRODUCTION / "knowledge_lifecycle.py"], ids=lambda p: p.stem
)
def test_lifecycle_replaces_old_vectors_before_revising_price(path, providers):
    knowledge = providers["agno.knowledge.knowledge"].Knowledge.return_value
    knowledge.get_content.return_value = ([], 0)
    runpy.run_path(str(path), run_name="__main__")
    operations = [
        call
        for call in knowledge.method_calls
        if call[0] in ("insert", "remove_vectors_by_name")
    ]
    first, duplicate, retire, replacement, cleanup = operations
    assert duplicate.kwargs == {**first.kwargs, "skip_if_exists": True}
    assert retire == cleanup and retire.args == (first.kwargs["name"],)
    assert replacement.kwargs["text_content"] != first.kwargs["text_content"]


@pytest.mark.parametrize("path", [ADVANCED / "prefix_search.py"], ids=lambda p: p.stem)
def test_prefix_search_compares_keyword_modes_on_the_same_table(path, providers):
    runpy.run_path(str(path), run_name="__main__")
    backend = providers["agno.vectordb.pgvector"].PgVector
    plain, prefix = (call.kwargs for call in backend.call_args_list)
    assert plain["search_type"] is providers["agno.vectordb.search"].SearchType.keyword
    assert prefix == {**plain, "prefix_match": True}
    backend.return_value.drop.assert_called_once_with()


@pytest.mark.parametrize(
    "path", [BUILDING_BLOCKS / "agentic_filtering.py"], ids=lambda p: p.stem
)
def test_agent_can_discover_filter_keys(path, providers):
    runpy.run_path(str(path), run_name="__main__")
    knowledge = providers["agno.knowledge.knowledge"].Knowledge
    assert (
        knowledge.call_args.kwargs["content_db"]
        is providers["agno.db.in_memory"].InMemoryDb.return_value
    )
    metadata = knowledge.return_value.insert.call_args.kwargs["metadata"]
    assert "course" in metadata and "cuisine" in metadata
    assert providers["agno.agent"].Agent.call_args.kwargs[
        "enable_agentic_knowledge_filters"
    ]


@pytest.mark.parametrize(
    "path", [CLOUD / "aws_s3.py", CLOUD / "multi_source.py"], ids=lambda p: p.stem
)
def test_s3_download_failures_leave_local_files_untouched(
    path, providers, monkeypatch, tmp_path
):
    monkeypatch.setenv("AWS_S3_BUCKET", "example")
    monkeypatch.setattr(sys, "argv", [str(path), "reports/setup.md"])
    providers["agno.vectordb.qdrant"].Qdrant.return_value.get_count.return_value = 1
    source = providers["agno.knowledge.remote_content"].S3Config.return_value
    original = tmp_path / "storage/setup.md"
    original.parent.mkdir()
    original.write_text("keep")
    staged = []

    def insert(*, remote_content, **kwargs):
        if remote_content is source.file.return_value:
            # Agno stages non-PDF S3 downloads under the working directory.
            local = Path.cwd() / "storage/setup.md"
            staged.append(local)
            assert local != original
            local.parent.mkdir(exist_ok=True)
            local.write_text("download")
            raise DemoFailure

    knowledge = providers["agno.knowledge.knowledge"].Knowledge.return_value
    knowledge.insert.side_effect = insert
    with pytest.raises(DemoFailure):
        runpy.run_path(str(path), run_name="__main__")
    assert Path.cwd() == tmp_path
    assert original.read_text() == "keep"
    assert not staged[0].exists()


@pytest.mark.parametrize(
    "path",
    [
        CLOUD / "aws_s3.py",
        CLOUD / "azure_blob.py",
        CLOUD / "azure_sas.py",
        CLOUD / "google_cloud_storage.py",
        CLOUD / "sharepoint_files.py",
    ],
    ids=lambda p: p.stem,
)
def test_cloud_requires_a_nonempty_path_before_setup(path, providers, monkeypatch):
    for args in ([], ["--folder", "/"]):
        monkeypatch.setattr(sys, "argv", [str(path), *args])
        with pytest.raises(SystemExit) as error:
            runpy.run_path(str(path), run_name="__main__")
        assert error.value.code == 2
        providers["agno.knowledge.knowledge"].Knowledge.assert_not_called()


@pytest.mark.parametrize(
    "path", [DOCS / "docs_agent_os.py", DOCS / "shared_tools.py"], ids=lambda p: p.stem
)
def test_docs_server_reuses_the_index(path, providers, monkeypatch):
    monkeypatch.setenv("DB_URL", "offline")
    monkeypatch.setenv("DOCS_URL", "https://docs.example.org")
    app = runpy.run_path(str(path))["app"]
    agent_os = providers["agno.os"]
    assert app() is agent_os.AgentOS.return_value.get_app.return_value
    docs = providers["agno.knowledge"].DocsKnowledge.return_value
    docs.refresh.assert_not_called()
    if path.name == "shared_tools.py":
        tools = providers["agno.agent"].Agent.call_args.kwargs["tools"]
        assert agent_os.MCPConfig.call_args.kwargs["tools"] is tools
    else:
        assert agent_os.AgentOS.call_args.kwargs["knowledge"] == [docs]


@pytest.mark.parametrize("path", [DOCS / "shared_tools.py"], ids=lambda p: p.stem)
def test_shared_tools_refuses_to_refresh_during_check(path, providers, monkeypatch):
    monkeypatch.setattr(
        sys, "argv", [str(path), "--check", "question", "/start", "--refresh"]
    )
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(path), run_name="__main__")
    assert error.value.code == 2
    providers["agno.db.postgres"].PostgresDb.assert_not_called()
