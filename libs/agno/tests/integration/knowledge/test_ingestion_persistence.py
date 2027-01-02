"""Run Python ingestion, AgentOS management and restart in three separate processes."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from agno.agent import Agent
from agno.knowledge import Knowledge
from agno.knowledge.embedder import Embedder
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.os import AgentOS, OSManager
from agno.tools.knowledge import KnowledgeManagementTools

AGENTS = "https://docs.example.com/agents"
TOOLS = "https://docs.example.com/tools"


class LocalEmbedder(Embedder):
    def get_embedding(self, text):
        return [1.0, float("agents" in text), float("tools" in text)]

    def get_embedding_and_usage(self, text):
        return self.get_embedding(text), None

    async def async_get_embedding(self, text):
        return self.get_embedding(text)

    async def async_get_embedding_and_usage(self, text):
        return self.get_embedding_and_usage(text)


class ToolModel(Model):
    """Ask Super Agent to ingest or the Knowledge Agent to search. Echo the real tool result."""

    def invoke(self, messages, **kwargs):
        if messages[-1].role == "tool":
            return ModelResponse(role="assistant", content=messages[-1].content)
        message = messages[-1].content
        if message in (AGENTS, TOOLS):
            function = {"name": "ingest_url", "arguments": json.dumps({"url": message, "max_pages": 1})}
        else:
            function = {"name": "search_knowledge_base", "arguments": '{"query":"agents and tools"}'}
        return ModelResponse(role="assistant", tool_calls=[{"id": "search", "type": "function", "function": function}])

    async def ainvoke(self, messages, **kwargs):
        return self.invoke(messages)

    def invoke_stream(self, messages, **kwargs):
        yield self.invoke(messages)

    async def ainvoke_stream(self, messages, **kwargs):
        yield self.invoke(messages)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


def _storage(schema):
    embedder = LocalEmbedder(dimensions=3)
    if schema:
        from agno.db.postgres import PostgresDb
        from agno.vectordb.pgvector import PgVector

        url = os.environ["AGNO_PAGE_TEST_DB_URL"]
        return PostgresDb(db_url=url, db_schema=schema), PgVector(
            db_url=url, schema=schema, table_name="docs", embedder=embedder
        )

    from agno.db.sqlite import SqliteDb
    from agno.vectordb.lancedb import LanceDb

    return SqliteDb(db_file="docs.db"), LanceDb(uri="lancedb", table_name="docs", embedder=embedder)


def _request(client, url=None):
    endpoint = "/teams/superagent/runs" if url else "/agents/docs/runs"
    response = client.post(endpoint, data={"message": url or "Search docs", "stream": "false"})
    assert response.status_code == 200, response.text
    return response.json()["content"]


def _run(stage, schema):
    db, vector = _storage(schema)
    knowledge = Knowledge(name="Product Docs", content_db=db, vector_db=vector)
    site = {
        AGENTS: "# Agents\n\nLegacy instructions for agents.\n\n## More\n\nLegacy advice.",
        TOOLS: "# Tools\n\nRegister tools.",
    }

    async def fetch(url, max_bytes):
        return url, site[url.removesuffix(".md")].encode(), "text/markdown"

    with patch("agno.knowledge.reader.utils.public_fetch._fetch", fetch):
        if stage == "initial":
            assert knowledge.ingest(url=AGENTS, max_pages=1).indexed == [AGENTS]
            return

        model = ToolModel(id="local", name="local", provider="test")
        agent = Agent(id="docs", name="Knowledge Agent", db=db, knowledge=knowledge, model=model, telemetry=False)
        tools = KnowledgeManagementTools(knowledge=knowledge, max_pages=1)
        server = AgentOS(
            db=db, agents=[agent], manager=OSManager(model=model, tools=[tools], access_docs=False), telemetry=False
        )
        with TestClient(server.get_app()) as client:
            if stage == "manage":
                before = _request(client)
                assert AGENTS in before and "Legacy instructions" in before
                added = json.loads(_request(client, TOOLS))
                assert added["indexed"] == [TOOLS], added
                site[AGENTS] = "# Agents\n\nInterim instructions."
                changed = json.loads(_request(client, AGENTS))
                assert changed["updated"] == [AGENTS], changed
                assert "Interim instructions" in _request(client)

                row = next(row for row in knowledge.get_content()[0] if row.metadata["_agno"]["source_url"] == AGENTS)
                site[AGENTS] = "# Agents\n\nUpdated instructions."
                response = client.post(f"/knowledge/content/{row.id}/refresh")
                assert response.status_code == 202, response.text
                assert response.json()["id"] == row.id
                assert knowledge.get_content()[1] == 2
            after = _request(client)
            assert AGENTS in after and "Updated instructions" in after
            assert TOOLS in after and "Register tools" in after
            assert "Legacy instructions" not in after
            assert knowledge.ingest(url=TOOLS, max_pages=1).skipped == [TOOLS]


@pytest.mark.parametrize("backend", ["lancedb", "pgvector"])
def test_ingestion_persists_across_agentos_restarts(backend, tmp_path):
    pytest.importorskip(backend)
    pytest.importorskip("bs4")
    schema = ""
    if backend == "pgvector":
        if not os.getenv("AGNO_PAGE_TEST_DB_URL"):
            pytest.skip("requires an isolated local AGNO_PAGE_TEST_DB_URL")
        url = make_url(os.environ["AGNO_PAGE_TEST_DB_URL"])
        assert url.host in ("127.0.0.1", "localhost", "::1")
        engine = create_engine(url)
        schema = "ingest_" + uuid4().hex
        with engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        for stage in ("initial", "manage", "restart"):
            subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), stage, schema],
                env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path), AGNO_TELEMETRY="false"),
                cwd=tmp_path,
                check=True,
                timeout=90,
            )
    finally:
        if schema:
            with engine.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            engine.dispose()


@pytest.mark.parametrize("backend", ["chromadb", "qdrant_client"])
def test_native_upsert_cannot_destroy_an_ingested_page(backend, tmp_path):
    pytest.importorskip(backend)
    pytest.importorskip("bs4")
    from agno.db.sqlite import SqliteDb

    embedder = LocalEmbedder(dimensions=3)
    if backend == "chromadb":
        from agno.vectordb.chroma import ChromaDb

        vector = ChromaDb(collection="docs_" + uuid4().hex, embedder=embedder, path=str(tmp_path))
    else:
        from agno.vectordb.qdrant import Qdrant

        vector = Qdrant(collection="docs", location=":memory:", embedder=embedder)

    knowledge = Knowledge(content_db=SqliteDb(db_url="sqlite:///:memory:"), vector_db=vector)
    tools = KnowledgeManagementTools(knowledge)
    assert "ingest_pages" in tools.functions
    for registry in (tools.functions, tools.async_functions):
        assert {"refresh_knowledge", "refresh_content"}.isdisjoint(registry)
    with patch("agno.knowledge.reader.utils.public_fetch._fetch") as fetch:
        fetch.return_value = (AGENTS, b"<main>Original instructions for agents</main>", "text/html")
        assert knowledge.ingest(url=AGENTS, max_pages=1).indexed == [AGENTS]
        assert knowledge.ingest(url=AGENTS, max_pages=1).skipped == [AGENTS]
        fetch.return_value = (AGENTS + "/", b"<main>Original instructions for agents</main>", "text/html")
        moved = knowledge.ingest(url=AGENTS + "/", max_pages=1)
        assert "cannot safely replace" in moved.failed[AGENTS]
        row = knowledge.get_content()[0][0]
        assert row.metadata["_agno"]["citation_url"] == row.metadata["_agno"]["fetch_url"] == AGENTS
        assert knowledge.search("agents")[0].meta_data["url"] == AGENTS
        fetch.return_value = (AGENTS, b"<main>Changed instructions for agents</main>", "text/html")
        result = knowledge.ingest(url=AGENTS, max_pages=1)
        assert "cannot safely replace" in result.failed[AGENTS]
        assert "Original instructions" in knowledge.search("agents")[0].content


@pytest.mark.parametrize("backend", ["chromadb", "qdrant_client"])
@pytest.mark.asyncio
async def test_async_gateway_used_for_insert_only_stores(backend, tmp_path):
    pytest.importorskip(backend)
    pytest.importorskip("bs4")
    openai = pytest.importorskip("openai")
    import httpx

    from agno.db.sqlite import SqliteDb
    from agno.knowledge.embedder.openai import OpenAIEmbedder

    calls = []

    def respond(request):
        calls.append(request.url.host)
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0, 0.0]}], "model": "test"})

    async with openai.AsyncOpenAI(
        api_key="unused",
        base_url="https://gateway.example/v1",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
    ) as gateway:
        embedder = OpenAIEmbedder(dimensions=3, async_client=gateway)
        # A previous sync operation can have initialized the default client.
        with patch("agno.knowledge.embedder.openai.OpenAIClient") as default:
            assert embedder.client is default.return_value
        if backend == "chromadb":
            from agno.vectordb.chroma import ChromaDb

            vector = ChromaDb(collection="docs_" + uuid4().hex, embedder=embedder, path=str(tmp_path))
        else:
            from agno.vectordb.qdrant import Qdrant

            vector = Qdrant(collection="docs", location=":memory:", embedder=embedder)

        knowledge = Knowledge(content_db=SqliteDb(db_file=str(tmp_path / "catalog.db")), vector_db=vector)
        with (
            patch("agno.knowledge.reader.utils.public_fetch._fetch") as fetch,
            patch("agno.knowledge.embedder.openai.OpenAIClient", side_effect=AssertionError("Wrong provider")),
        ):
            fetch.return_value = (AGENTS, b"<main>Guide for agents</main>", "text/html")
            assert (await knowledge.aingest(url=AGENTS, max_pages=1, user_id="alice")).indexed == [AGENTS]
            assert (await knowledge.aingest(url=AGENTS, max_pages=1, user_id="alice")).skipped == [AGENTS]
            assert calls == ["gateway.example"]
            assert not gateway.is_closed()


def test_chroma_interrupted_first_insert_can_be_removed_and_reingested(tmp_path):
    pytest.importorskip("chromadb")
    pytest.importorskip("bs4")
    from agno.db.sqlite import SqliteDb
    from agno.vectordb.chroma import ChromaDb

    vector = ChromaDb(
        collection="docs_" + uuid4().hex,
        embedder=LocalEmbedder(dimensions=3),
        persistent_client=True,
        path=str(tmp_path),
    )
    knowledge = Knowledge(content_db=SqliteDb(db_file=str(tmp_path / "pages.db")), vector_db=vector)
    save = knowledge._ainsert_contents_db

    async def interrupt(page, vectors_indexed=None):
        if vectors_indexed:
            raise RuntimeError("Interrupted after inserting vectors")
        await save(page, vectors_indexed=vectors_indexed)

    with patch("agno.knowledge.reader.utils.public_fetch._fetch") as fetch:
        fetch.return_value = (TOOLS, b"<main>Other page</main>", "text/html")
        assert knowledge.ingest(url=TOOLS, max_pages=1).indexed == [TOOLS]
        fetch.return_value = (AGENTS, b"<main>Agent guide</main>", "text/html")
        with patch.object(knowledge, "_ainsert_contents_db", interrupt):
            assert AGENTS in knowledge.ingest(url=AGENTS, max_pages=1).failed
        assert "cannot safely replace" in knowledge.ingest(url=AGENTS, max_pages=1).failed[AGENTS]
        row = next(r for r in knowledge.get_content()[0] if r.metadata["_agno"]["source_url"] == AGENTS)
        assert row.status.value == "failed"
        assert knowledge.remove_content_by_id(row.id)
        assert knowledge.ingest(url=AGENTS, max_pages=1).indexed == [AGENTS]
        assert sorted(d.meta_data["url"] for d in knowledge.search("agents")) == [AGENTS, TOOLS]


@pytest.mark.parametrize("options", [{}, {"isolation_level": "AUTOCOMMIT"}, {"connect_args": {"autocommit": True}}])
def test_pgvector_failed_replacement_rolls_back(options):
    pytest.importorskip("pgvector")
    pytest.importorskip("bs4")
    from agno.db.sqlite import SqliteDb
    from agno.vectordb.pgvector import PgVector

    if not os.getenv("AGNO_PAGE_TEST_DB_URL"):
        pytest.skip("requires an isolated local AGNO_PAGE_TEST_DB_URL")
    url = make_url(os.environ["AGNO_PAGE_TEST_DB_URL"])
    assert url.host in ("127.0.0.1", "localhost", "::1")
    engine = create_engine(url, pool_size=1, **options)
    schema = "ingest_" + uuid4().hex
    try:
        with engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        vector = PgVector(db_engine=engine, schema=schema, table_name="docs", embedder=LocalEmbedder(dimensions=3))
        knowledge = Knowledge(content_db=SqliteDb(db_url="sqlite:///:memory:"), vector_db=vector)
        with patch("agno.knowledge.reader.utils.public_fetch._fetch") as fetch:
            fetch.return_value = (AGENTS, b"<main>Original instructions</main>", "text/html")
            assert knowledge.ingest(url=AGENTS, max_pages=1).indexed == [AGENTS]
            with engine.begin() as conn:
                conn.execute(text(f"""ALTER TABLE "{schema}".docs ADD CHECK (content NOT LIKE '%Rejected%')"""))
            fetch.return_value = (AGENTS, b"<main>Rejected replacement</main>", "text/html")
            assert AGENTS in knowledge.ingest(url=AGENTS, max_pages=1).failed
            assert "Original instructions" in knowledge.search("agents")[0].content
            fetch.return_value = (AGENTS, b"<main>Corrected instructions</main>", "text/html")
            assert knowledge.ingest(url=AGENTS, max_pages=1).updated == [AGENTS]
            assert "Corrected instructions" in knowledge.search("agents")[0].content
            with engine.connect() as conn:
                assert conn.connection.driver_connection.autocommit is bool(options)
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("backend", ["chromadb", "lancedb"])
async def test_management_search_isolates_identical_pages_before_deduplication(backend, tmp_path):
    pytest.importorskip(backend)
    pytest.importorskip("bs4")
    from agno.db.sqlite import SqliteDb
    from agno.knowledge.document import Document
    from agno.run import RunContext

    embedder = LocalEmbedder(dimensions=3)
    if backend == "chromadb":
        from agno.vectordb.chroma import ChromaDb

        vector = ChromaDb(collection="docs_" + uuid4().hex, embedder=embedder, path=str(tmp_path))
    else:
        from agno.vectordb.lancedb import LanceDb

        vector = LanceDb(uri=str(tmp_path / "vectors"), table_name="docs", embedder=embedder)
        other_handle = LanceDb(uri=str(tmp_path / "vectors"), table_name="docs", embedder=embedder)
        # Give the collections distinct public IDs to exercise the shared vector store check.
        with pytest.raises(ValueError, match="distinct names"):
            KnowledgeManagementTools(
                [
                    Knowledge(name="Docs", db=SqliteDb(db_file=str(tmp_path / "a.db")), vector_db=vector),
                    Knowledge(
                        id="archive", name="Docs", db=SqliteDb(db_file=str(tmp_path / "b.db")), vector_db=other_handle
                    ),
                ]
            )

    db = SqliteDb(db_file=str(tmp_path / "catalog.db"))
    bases = [Knowledge(name=name, db=db, vector_db=vector) for name in ("First", "Team's Docs")]
    tools = KnowledgeManagementTools(bases)
    ctx = RunContext(run_id="r", session_id="s")
    with patch("agno.knowledge.reader.utils.public_fetch._fetch") as fetch:
        fetch.return_value = (AGENTS, b"<main>Instructions for agents</main>", "text/html")
        for kb in bases:
            assert (await kb.aingest(urls=[AGENTS])).indexed == [AGENTS]
    # A third collection fills the entire candidate window with closer matches.
    vector.insert(
        content_hash="other",
        documents=[
            Document(content=f"tools {i}", content_id=str(i), meta_data={"linked_to": "Other"}) for i in range(101)
        ],
    )
    for kb, entry in zip(bases, json.loads(tools.list_knowledge_bases(ctx))["knowledge_bases"]):
        expected = {row.id for row in (await kb._owned_contents(None))}
        assert len(expected) == 1
        assert ("refresh_content" in entry["capabilities"]) == (backend == "lancedb")
        for result in (
            tools.search_knowledge_content(ctx, "tools", knowledge_id=entry["id"]),
            await tools.asearch_knowledge_content(ctx, "tools", knowledge_id=entry["id"]),
        ):
            assert {doc["content_id"] for doc in json.loads(result)["results"]} == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", [None, "alice"])
async def test_python_updates_toolkit_text_and_folder_without_stale_vectors(tmp_path, owner):
    pytest.importorskip("lancedb")
    from agno.db.sqlite import SqliteDb
    from agno.run import RunContext
    from agno.vectordb.lancedb import LanceDb

    db = SqliteDb(db_file=str(tmp_path / "catalog.db"))
    vector = LanceDb(uri=str(tmp_path / "vectors"), table_name="docs", embedder=LocalEmbedder(dimensions=3))
    kb = Knowledge(name="Docs", db=db, vector_db=vector)
    ctx = RunContext(run_id="r", session_id="s", user_id=owner)
    tools = KnowledgeManagementTools(kb, ingest_text=True, ingest_path=True, scope="user" if owner else "shared")
    folder = tmp_path / "notes"
    folder.mkdir()
    path = folder / "guide.txt"
    path.write_text("obsolete guide")
    assert json.loads(tools.ingest_text(ctx, "intro", "obsolete introduction", metadata={"topic": "agents"}))["ok"]
    assert json.loads(tools.ingest_path(ctx, str(folder)))["ok"]
    initial = {row.id for row in await kb._owned_contents(owner)}
    assert len(initial) == 3

    # A new instance must resolve the same records after a restart.
    kb = Knowledge(name="Docs", db=db, vector_db=vector)
    path.write_text("current guide")
    if owner:
        await kb.ainsert(name="intro", text_content="current introduction", metadata={"topic": "agents"}, user_id=owner)
        await kb.ainsert(path=str(folder), user_id=owner)
    else:
        kb.insert(name="intro", text_content="current introduction", metadata={"topic": "agents"})
        kb.insert(path=str(folder))
    hits = kb.search("guide", max_results=10, user_id=owner)
    assert {d.content.strip() for d in hits} == {"current introduction", "current guide"}
    assert {row.id for row in await kb._owned_contents(owner)} == initial


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", [None, "alice"])
async def test_sdk_upgrade_preserves_uploads_and_folder_refresh(tmp_path, owner):
    import hashlib

    pytest.importorskip("lancedb")
    from agno.db.sqlite import SqliteDb
    from agno.run import RunContext
    from agno.vectordb.lancedb import LanceDb

    db = SqliteDb(db_file=str(tmp_path / "catalog.db"))
    vector = LanceDb(uri=str(tmp_path / "vectors"), table_name="docs", embedder=LocalEmbedder(dimensions=3))
    kb = Knowledge(name="Docs", db=db, vector_db=vector)
    folder = tmp_path / "notes"
    folder.mkdir()
    guide = folder / "guide.txt"
    guide.write_text("old guide")
    path = tmp_path / "standalone.txt"
    path.write_text("old file")

    # Seed the catalog with the SDK's original hashes, independent of the current implementation.
    def sdk_hash(content, **kwargs):
        parts = [hashlib.sha256(owner.encode()).hexdigest()[:16]] if owner else []
        if content.name:
            parts.append(content.name)
        parts.append(content.path or "Text")
        return hashlib.sha256(":".join(parts).encode()).hexdigest()

    with patch.object(kb, "_build_content_hash", sdk_hash):
        kb.insert(name="intro", text_content="old intro", user_id=owner)
        kb.insert(path=str(path), user_id=owner)
        kb.insert(path=str(folder), user_id=owner)
    original = {r.name: r.id for r in kb.get_content(user_id=owner)[0]}
    assert len(original) == 4

    kb = Knowledge(name="Docs", db=db, vector_db=vector)
    guide.write_text("current guide")
    path.write_text("current file")
    if owner is None:
        agent = Agent(knowledge=kb, db=db, telemetry=False)
        with TestClient(AgentOS(db=db, agents=[agent], telemetry=False).get_app()) as client:
            response = client.post(f"/knowledge/content/{original['notes']}/refresh")
            assert response.status_code == 202, response.text
        assert {r.id for r in kb.get_content()[0]} == set(original.values())
        assert "current guide" in {d.content.strip() for d in kb.search("guide")}
        kb.insert(name="intro", text_content="current intro")
        kb.insert(path=str(path))
        kb.insert(path=str(folder))
    else:
        ctx = RunContext(run_id="r", session_id="s", user_id=owner)
        tools = KnowledgeManagementTools(kb, ingest_text=True, ingest_path=True, scope="user")
        assert json.loads(await tools.aingest_text(ctx, "intro", "current intro"))["id"] == original["intro"]
        assert json.loads(await tools.aingest_path(ctx, str(path)))["site_id"] == original[path.name]
        assert json.loads(await tools.aingest_path(ctx, str(folder)))["site_id"] == original["notes"]
    assert {row.id for row in kb.get_content(user_id=owner)[0]} == set(original.values())
    assert {doc.content.strip() for doc in kb.search("guide", max_results=10, user_id=owner)} == {
        "current guide",
        "current intro",
        "current file",
    }
    other = Knowledge(name="Other", db=db, vector_db=vector)
    other.insert(name="intro", text_content="different intro", user_id=owner)
    other.insert(path=str(folder), user_id=owner)
    assert set(original.values()).isdisjoint(row.id for row in other.get_content(user_id=owner)[0])
    assert {row.id for row in kb.get_content(user_id=owner)[0]} == set(original.values())


if __name__ == "__main__":
    _run(*sys.argv[1:])


def test_super_agent_ingests_in_the_background_and_product_agent_searches(tmp_path, monkeypatch):
    import time

    pytest.importorskip("lancedb")
    pytest.importorskip("bs4")
    monkeypatch.chdir(tmp_path)
    db, vector = _storage("")
    knowledge = Knowledge(db=db, name="Docs", vector_db=vector, allowed_hosts=["docs.example.com"])
    model = ToolModel(id="local", name="local", provider="test")
    agent = Agent(id="docs", db=db, knowledge=knowledge, model=model, telemetry=False)
    server = AgentOS(
        db=db,
        agents=[agent],
        knowledge=[knowledge],
        manager=OSManager(model=model, manage_knowledge=True, access_docs=False, report_finished_work=False),
        telemetry=False,
    )

    async def fetch(url, max_bytes):
        if url == TOOLS:
            return url, b"<html><main><h1>Tools</h1><p>Register tools with the agent.</p></main></html>", "text/html"
        raise ValueError("Unavailable")

    with (
        patch("agno.knowledge.reader.utils.public_fetch._fetch", fetch),
        TestClient(server.get_app()) as client,
    ):
        receipt = json.loads(_request(client, TOOLS))
        assert receipt["started"] and receipt["component_id"] == "manage-knowledge", receipt
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not knowledge.get_status().content_count:
            time.sleep(0.05)
        assert knowledge.get_status().failed_count == 0
        assert "Register tools" in _request(client)
