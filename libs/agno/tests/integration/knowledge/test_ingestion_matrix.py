"""Exercise persistent SDK connections and real vector stores without paid requests."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge

pytest.importorskip("bs4")


@pytest.fixture(scope="module")
def endpoint():
    # HTTP/1.1 keep-alive reproduces reuse of a connection bound to a closed loop.
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            vector = [1.0, 0.0, 0.0]
            if "texts" in body:  # Cohere
                result = {
                    "id": "test",
                    "texts": body["texts"],
                    "embeddings": [vector],
                    "response_type": "embeddings_floats",
                }
            elif self.path.endswith("/api/embed"):  # Ollama
                result = {"model": "test", "embeddings": [vector]}
            else:
                result = {
                    "id": "test",
                    "object": "list",
                    "model": "test",
                    "data": [{"object": "embedding", "index": 0, "embedding": vector}],
                    "usage": {"prompt_tokens": 1, "total_tokens": 1},
                }
            data = json.dumps(result).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def pages(monkeypatch):
    data = {f"https://site{i}.example.org/guide.md": f"# Guide {i}\n\nOriginal guide" for i in range(3)}

    async def fetch(url, max_bytes):
        return url, data[url].encode(), "text/markdown"

    monkeypatch.setattr("agno.knowledge.reader.utils.public_fetch._fetch", fetch)
    return data


@pytest.fixture
def collection(request, tmp_path):
    backend = getattr(request, "param", "lancedb")
    pytest.importorskip(backend)
    name = "docs_" + uuid4().hex
    if backend == "pgvector":
        url = os.getenv("AGNO_PAGE_TEST_DB_URL")
        if not url:
            pytest.skip("requires an isolated local AGNO_PAGE_TEST_DB_URL")
        assert make_url(url).host in ("127.0.0.1", "localhost", "::1")
        engine = create_engine(url)
        with engine.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{name}"'))

    def create(embedder):
        if backend == "pgvector":
            from agno.db.postgres import PostgresDb
            from agno.vectordb.pgvector import PgVector

            return Knowledge(
                content_db=PostgresDb(db_url=url, db_schema=name),
                vector_db=PgVector(db_url=url, schema=name, table_name="docs", embedder=embedder),
            )
        if backend == "lancedb":
            from agno.vectordb.lancedb import LanceDb

            vector = LanceDb(uri=str(tmp_path / "vectors"), table_name=name, embedder=embedder)
        elif backend == "chromadb":
            from agno.vectordb.chroma import ChromaDb

            vector = ChromaDb(
                path=str(tmp_path / "vectors"), collection=name, embedder=embedder, persistent_client=True
            )
        else:
            from agno.vectordb.qdrant import Qdrant

            vector = Qdrant(collection=name, location=":memory:", embedder=embedder)
        return Knowledge(content_db=SqliteDb(db_file=str(tmp_path / "catalog.db")), vector_db=vector)

    try:
        yield create
    finally:
        if backend == "pgvector":
            with engine.begin() as conn:
                conn.execute(text(f'DROP SCHEMA "{name}" CASCADE'))
            engine.dispose()


@pytest.mark.parametrize("provider", ["ollama", "cohere", "mistral", "openai_like", "azure_openai"])
def test_repeat_sync_ingestion_with_real_clients(provider, endpoint, pages, collection):
    module = pytest.importorskip("agno.knowledge.embedder." + provider, exc_type=ImportError)
    if provider == "ollama":
        embedder = module.OllamaEmbedder(host=endpoint, dimensions=3)
    elif provider == "cohere":
        embedder = module.CohereEmbedder(api_key="test", client_params={"base_url": endpoint}, dimensions=3)
    elif provider == "mistral":
        embedder = module.MistralEmbedder(api_key="test", endpoint=endpoint, dimensions=3)
    elif provider == "azure_openai":
        embedder = module.AzureOpenAIEmbedder(
            api_key="test", azure_endpoint=endpoint, azure_deployment="test", dimensions=3
        )
    else:
        embedder = module.OpenAILikeEmbedder(api_key="test", base_url=endpoint, dimensions=3)
    kb = collection(embedder)
    for url in pages:
        assert kb.ingest(url=url, max_pages=1).indexed == [url]
    url = next(iter(pages))
    assert kb.search("guide")
    assert kb.ingest(url=url, max_pages=1).skipped == [url]
    pages[url] += " revised"
    assert kb.ingest(url=url, max_pages=1).updated == [url]
    assert any("revised" in doc.content for doc in kb.search("guide"))


@pytest.mark.parametrize("collection", ["lancedb", "pgvector", "chromadb", "qdrant_client"], indirect=True)
@pytest.mark.asyncio
async def test_mixed_gateway_workflow(collection, pages, monkeypatch):
    openai = pytest.importorskip("openai")
    from agno.knowledge.embedder.openai import OpenAIEmbedder

    calls = []

    def respond(request):
        calls.append(request.url.host)
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0, 0.0]}], "model": "test"})

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    async with openai.AsyncOpenAI(
        api_key="test",
        base_url="https://async.example",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
    ) as client:
        embedder = OpenAIEmbedder(dimensions=3, async_client=client)
        kb = collection(embedder)
        first, second, third = pages
        with pytest.raises(ValueError, match="aingest"):
            kb.ingest(url=first, max_pages=1)
        assert not calls and kb.get_content()[1] == 0
        assert (await kb.aingest(url=first, max_pages=1)).indexed == [first]
        assert (await kb.aingest(url=second, max_pages=1)).indexed == [second]
        assert calls == ["async.example"] * 2
        with openai.OpenAI(
            api_key="test",
            base_url="https://sync.example",
            http_client=httpx.Client(transport=httpx.MockTransport(respond)),
        ) as sync:
            embedder.openai_client = sync
            assert kb.ingest(url=third, max_pages=1).indexed == [third]
            assert calls[-1] == "sync.example"
            extra = "https://more.example.org/extra.md"
            pages[extra] = "# More guides\n\nRead this page."
            result = await kb.aingest(url=extra, max_pages=1)
            assert result.indexed == [extra], result.failed
            assert calls[-1] == "async.example"
            assert kb.ingest(url=first, max_pages=1).skipped == [first]
            assert kb.search("guide")
            assert calls[-1] == "sync.example"
            assert not sync.is_closed() and not client.is_closed()


def test_sync_http_transport(collection, pages):
    pytest.importorskip("openai")
    from agno.knowledge.embedder.openai import OpenAIEmbedder

    def respond(request):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0, 0.0]}], "model": "test"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        kb = collection(OpenAIEmbedder(dimensions=3, api_key="test", client_params={"http_client": client}))
        for url in pages:
            assert kb.ingest(url=url, max_pages=1).indexed == [url]
        assert not client.is_closed


@pytest.mark.parametrize("collection", ["lancedb", "pgvector", "chromadb", "qdrant_client"], indirect=True)
@pytest.mark.parametrize("retry", ["report", "agentos"])
def test_recover_first_import_keeps_source_and_citation(collection, monkeypatch, retry):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agno.knowledge.embedder import Embedder
    from agno.os.routers.knowledge import get_knowledge_router

    class Local(Embedder):
        def get_embedding(self, text):
            return [1.0, 0.0, 0.0]

        def get_embedding_and_usage(self, text):
            return self.get_embedding(text), None

        async def async_get_embedding_and_usage(self, text):
            return self.get_embedding_and_usage(text)

    kb = collection(Local(dimensions=3))
    root = "https://docs.example.org"
    url = root + "/guide"
    pages = {
        root: "<main>Welcome</main>",
        root + "/llms.txt": "- [Guide](/guide.md)",
        root + "/sitemap.xml": f"<urlset><url><loc>{url}/</loc></url></urlset>",
    }

    async def fetch(target, max_bytes):
        if target not in pages:
            httpx.Response(
                503 if target == url + ".md" else 404, request=httpx.Request("GET", target)
            ).raise_for_status()
        return target, pages[target].encode(), "text/html"

    monkeypatch.setattr("agno.knowledge.reader.utils.public_fetch._fetch", fetch)
    report = kb.ingest(url=root, max_pages=2)
    assert report.failed == {url: "HTTP 503"}
    row = next(r for r in kb.get_content()[0] if r.metadata["_agno"]["source_url"] == url)
    assert kb.ingest(url=url, max_pages=1).failed == report.failed
    pages[url + ".md"] = "# Guide\n\nRecovered page"
    if retry == "report":
        assert kb.ingest(url=next(iter(report.failed)), max_pages=1).indexed == [url]
    else:
        app = FastAPI()
        app.include_router(get_knowledge_router([kb]))
        with TestClient(app) as client:
            assert client.post(f"/knowledge/content/{row.id}/refresh").status_code == 202
    assert kb.get_content_by_id(row.id).metadata["_agno"]["citation_url"] == url + "/"
    (doc,) = [d for d in kb.search("guide") if "Recovered page" in d.content]
    assert doc.meta_data["url"] == url + "/" and doc.content.startswith(f"Source: {url}/\n")
    assert url in kb.ingest(url=root, max_pages=2).skipped


@pytest.mark.parametrize(
    "module,provider,sync_field",
    [
        ("ollama", "OllamaEmbedder", "ollama_client"),
        ("cohere", "CohereEmbedder", "cohere_client"),
        ("huggingface", "HuggingfaceCustomEmbedder", "huggingface_client"),
        ("voyageai", "VoyageAIEmbedder", "voyage_client"),
    ],
)
@pytest.mark.asyncio
async def test_supplied_clients_never_fall_back_to_provider_defaults(
    module, provider, sync_field, collection, pages, monkeypatch
):
    from unittest.mock import AsyncMock, Mock

    cls = getattr(pytest.importorskip("agno.knowledge.embedder." + module, exc_type=ImportError), provider)
    embedder = cls(dimensions=3, async_client=object())
    kb = collection(embedder)
    first, second, third = pages
    sync = Mock(return_value=([1.0, 0.0, 0.0], None))
    asynchronous = AsyncMock(return_value=([1.0, 0.0, 0.0], None))
    monkeypatch.setattr(embedder, "get_embedding_and_usage", sync)
    monkeypatch.setattr(embedder, "async_get_embedding_and_usage", asynchronous)
    with pytest.raises(ValueError, match="aingest"):
        kb.ingest(url=first, max_pages=1)
    assert (await kb.aingest(url=first, max_pages=1)).indexed == [first]
    setattr(embedder, sync_field, object())
    assert kb.ingest(url=second, max_pages=1).indexed == [second]
    embedder.async_client = None
    assert (await kb.aingest(url=third, max_pages=1)).indexed == [third]
    assert sync.call_count == 2 and asynchronous.await_count == 1


@pytest.mark.parametrize("collection", ["lancedb", "pgvector"], indirect=True)
@pytest.mark.parametrize("status", [401, 429])
@pytest.mark.asyncio
async def test_expired_gateway_during_refresh_preserves_search(collection, pages, status):
    openai = pytest.importorskip("openai")
    from agno.knowledge.embedder.azure_openai import AzureOpenAIEmbedder

    calls = []

    def respond(request):
        calls.append(request.url.host)
        if len(calls) == 3:
            return httpx.Response(status, json={"error": {"message": "Gateway rejected the request"}})
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0, 0.0]}], "model": "test"})

    with openai.AzureOpenAI(
        azure_endpoint="https://gateway.example",
        api_key="unused",
        api_version="2024-10-21",
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
        max_retries=0,
    ) as gateway:
        kb = collection(AzureOpenAIEmbedder(dimensions=3, openai_client=gateway))
        url = next(iter(pages))
        assert kb.ingest(url=url, max_pages=1).indexed == [url]
        await kb.ainsert(name="Extra", text_content="Another note")
        assert len(calls) == 2
        pages[url] += " revised"
        failed = await kb.aingest(url=url, max_pages=1)
        assert url in failed.failed and failed.warnings
        assert any("Original guide" in doc.content and "revised" not in doc.content for doc in kb.search("guide"))
        assert kb.ingest(url=url, max_pages=1).updated == [url]
        assert any("revised" in doc.content for doc in kb.search("guide"))
        assert calls == ["gateway.example"] * 6
