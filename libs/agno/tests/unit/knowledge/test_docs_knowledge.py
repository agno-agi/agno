"""Offline configuration and transport contracts for documentation knowledge."""

import re

import httpx
import pytest
from sqlalchemy import event

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge, Knowledge, SearchResultFormat
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.page import DocumentationMarkdown, PageSearchConfig, SyncFailed
from agno.knowledge.page._source import PageSource
from agno.utils.bounded import WorkBudget
from agno.vectordb.pgvector import HNSW, PgVector, SearchType

SITE = "https://docs.example.org/guide"
LOCAL = "http://host.docker.internal:3000"


@pytest.fixture
def db():
    database = PostgresDb(db_url="postgresql+psycopg://localhost/offline", db_schema="manuals")
    event.listen(database.db_engine, "do_connect", lambda *args: pytest.fail("constructor opened a connection"))
    return database


def test_configuration_and_identity(db):
    docs = DocsKnowledge(db=db, url=SITE)
    assert isinstance(docs, Knowledge) and docs.content_db is db
    assert docs.index_url == SITE + "/llms.txt" and docs.public_url == SITE
    vector, store = docs.vector_db, docs.page_store
    assert store.backend.db_engine is vector.db_engine is db.db_engine
    assert store.backend.db_schema == vector.schema == "manuals"
    assert store.max_file_bytes == 4 * 1024**2 and store.max_namespace_bytes == 256 * 1024**2
    assert vector.search_type == SearchType.hybrid and vector.vector_index.ef_search == 200
    assert vector.embedder.id == "text-embedding-3-small" and vector.dimensions == 1536
    assert docs.filesystem is docs.filesystem
    for url in (SITE + "/", SITE + "/llms.txt", "HTTPS://DOCS.example.org:443/guide/llms.txt/"):
        other = DocsKnowledge(db=db, url=url, name="Renamed")
        assert other.id != docs.id and other.vector_db.table_name == vector.table_name
        assert other.page_store.namespace == store.namespace and other.index_url == docs.index_url
    assert DocsKnowledge(db=db, url=SITE + "2").id != docs.id
    legacy = DocsKnowledge(db=db, url=SITE, id="Mixed / '; DROP TABLE docs; --" * 50)
    assert re.fullmatch("[a-z_][a-z0-9_]{0,62}", legacy.vector_db.table_name)
    assert legacy.id == legacy.id.strip() and "/" not in legacy.id
    with pytest.raises(ValueError, match="id"):
        DocsKnowledge(db=db, url=SITE, id="  ")
    risky = DocsKnowledge(db=db, url=SITE, id="Manual.V2-Docs")
    assert re.fullmatch("[a-z_][a-z0-9_]{0,62}", risky.vector_db.table_name)
    assert risky.page_store.namespace != store.namespace
    assert risky._pages().lock_key != docs._pages().lock_key


@pytest.mark.parametrize("filename", ["llms-full.txt", "other.txt"])
def test_reject_unsupported_index(db, filename):
    with pytest.raises(ValueError, match="llms.txt"):
        DocsKnowledge(db=db, url=SITE + "/" + filename)


def test_overrides(db):
    embedder = OpenAIEmbedder(id="text-embedding-3-large", dimensions=1024)
    docs = DocsKnowledge(db=db, url=SITE, embedder=embedder)
    assert docs.vector_db.embedder is embedder
    vector = PgVector(db=db, table_name="existing", vector_index=HNSW(ef_search=80), embedder=embedder)
    config = PageSearchConfig(enable_seqscan=False)
    explicit = DocsKnowledge(db=db, url=SITE, vector_db=vector, page_search=config)
    assert explicit.vector_db is vector and vector.vector_index.ef_search == 80
    assert explicit._pages().search_config is config
    with pytest.raises(ValueError, match="embedder on the supplied vector_db"):
        DocsKnowledge(db=db, url=SITE, vector_db=vector, embedder=embedder)
    with pytest.raises(ValueError, match="PgVector"):
        DocsKnowledge(db=db, url=SITE, vector_db=object())
    with pytest.raises(ValueError, match="logical database"):
        DocsKnowledge(
            db=db, url=SITE, vector_db=PgVector(db_url="postgresql+psycopg://localhost/other", table_name="other")
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_search_format_inheritance_and_overrides(db, async_mode):
    import json
    from unittest.mock import AsyncMock, Mock

    from agno.knowledge.page import SearchHit, SearchResult
    from agno.run.agent import RunInput

    default = SearchResultFormat(score_field="confidence", score_precision=3, strip_trailing_slash=True)
    override = SearchResultFormat(score_precision=2)
    docs = DocsKnowledge(db=db, url=SITE, search_result_format=default)
    other = DocsKnowledge(db=db, url=SITE, search_result_format=SearchResultFormat(max_output_bytes=128))
    hit = SearchHit(
        path="/guide.md",
        url=SITE + "/",
        title="Guide",
        revision="v1",
        content="Guide text",
        rank=1,
        chunk_id="c",
        score=0.832178,
    )
    raw = SearchResult(results=(hit,))
    docs.search_pages = other.search_pages = Mock(return_value=raw)
    docs.asearch_pages = other.asearch_pages = AsyncMock(return_value=raw)

    async def search(source, **options):
        tool = await source.asearch_tool(**options) if async_mode else source.search_tool(**options)
        result = await tool.ainvoke(query="guide") if async_mode else tool.invoke(query="guide")
        return result.structured_content

    async def context(**options):
        provider = docs.context(expand_pages=False, renderer=lambda evidence: json.dumps(evidence.search), **options)
        turn = RunInput("  guide  ")
        return json.loads(await provider.__acall__(turn) if async_mode else provider(turn))

    custom = await search(docs, search_result_format=override)
    assert custom == await context(search_result_format=override) == override.format(raw)
    assert custom["results"][0]["score"] == 0.83 and custom["results"][0]["url"] == hit.url
    assert (await search(other)) == {"results": [], "truncated": True, "omitted_count": 1}
    inherited = await search(docs)
    assert inherited == await context() == default.format(raw)
    assert inherited["results"][0]["confidence"] == 0.832 and inherited["results"][0]["url"] == SITE
    assert docs.search_result_format is default
    assert docs.get_tools()[0].name == "search_knowledge_base"


def test_effective_normalization_version(db, monkeypatch):
    from agno.knowledge.page._coordinator import _index_fingerprint
    from agno.knowledge.reader.utils import mdx

    def version(**kwargs):
        docs = DocsKnowledge(db=db, url=SITE, transform=DocumentationMarkdown(**kwargs))
        return _index_fingerprint(docs.vector_db, docs.index_version)

    initial = version(profile="fumadocs")
    markdown = version()
    monkeypatch.setitem(mdx._PROFILE_REVISIONS, "fumadocs", 2)
    assert initial != version(profile="fumadocs")
    assert markdown == version() == version(strip_esm=False)
    assert len({version(profile=p) for p in ("markdown", "fumadocs", "mintlify")}) == 3
    assert version(profile="fumadocs") == version(profile="fumadocs", unescape_serializer=True)
    assert version(profile="fumadocs") != version(profile="fumadocs", strip_esm=False)
    assert version(profile="mintlify") != version(profile="mintlify", strip_index_preamble=False)
    assert version(profile="mintlify", component_aliases={"B": "Note", "A": "Tip"}) == version(
        profile="mintlify", component_aliases={"A": "Tip", "B": "Note"}
    )
    for transform in (
        lambda text, *, path: text,
        DocumentationMarkdown(profile="fumadocs", component_renderers={"A": str}),
    ):
        with pytest.raises(ValueError, match="index_version"):
            DocsKnowledge(db=db, url=SITE, transform=transform)
        assert DocsKnowledge(db=db, url=SITE, transform=transform, index_version="custom").index_version == "custom"
    with pytest.raises(ValueError, match="profile"):
        DocsKnowledge(db=db, url=SITE, format="html")


@pytest.mark.parametrize("url", [LOCAL, "http://localhost:3000", "http://127.0.0.1:8000", "http://[::1]:3000"])
def test_local_url_selects_only_the_configured_origin(db, url):
    docs = DocsKnowledge(db=db, url=url)
    assert docs.public_url == url
    assert docs.index_url == url + "/llms.txt"
    assert docs._local_origin == url
    assert DocsKnowledge(db=db, url=docs.index_url).id == docs.id
    with pytest.raises(ValueError):
        PageSource(docs.index_url, None, WorkBudget(3))
    with pytest.raises(ValueError):
        DocsKnowledge(db=db, url=SITE, public_url=url)


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.example.org",
        "http://localhost.example.org",
        "http://localhost@evil",
        "http://10.0.0.1",
        "http://169.254.169.254",
        "http://localhost:100000",
        "http://localhost?x",
        "https://docs.example.org:81",
        "https://user@docs.example.org",
    ],
)
def test_reject_untrusted_origins(db, url):
    with pytest.raises(ValueError):
        DocsKnowledge(db=db, url=url)


def test_local_transport_reuses_fetch_bounds_and_never_follows_redirects(db, monkeypatch):
    requests = []

    def handle(request):
        requests.append(str(request.url))
        if request.url.path == "/llms.txt":
            return httpx.Response(
                200,
                text="- [One](/one.md)\n- [Other](http://localhost:3000/two.md)\n- [Bad](http://host.docker.internal:3001/three.md)",
            )
        if request.url.path == "/one.md":
            return httpx.Response(302, headers={"Location": LOCAL + "/two.md"})
        return httpx.Response(200, content=b"12345")

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs))
    docs = DocsKnowledge(db=db, url=LOCAL + "/llms.txt", public_url="http://localhost:3000")
    source = PageSource(docs.index_url, docs.public_url, WorkBudget(5), local_origin=docs._local_origin)
    pages = source.discover()
    assert list(pages) == ["/one.md"] and not source.complete
    assert pages["/one.md"].citation_url == "http://localhost:3000/one"
    for target in (LOCAL + "/one.md", LOCAL + "/two.md"):
        with pytest.raises(SyncFailed):
            source.fetch(target, 4)
    with pytest.raises(ValueError):
        source.fetch("http://localhost:3000/two.md", 10)
    assert requests == [source.url, LOCAL + "/one.md", LOCAL + "/two.md"]


def test_registry_agent_team_and_tools(db):
    from agno.agent import Agent
    from agno.registry import Registry
    from agno.team import Team

    docs = DocsKnowledge(db=db, url=SITE, name="Manual")
    agent = Agent(id="reader", name="Reader", knowledge=docs, search_knowledge=True)
    registry = Registry(knowledge=[docs], agents=[agent])
    team = Team(name="Readers", members=[agent], knowledge=docs, search_knowledge=True)
    assert registry.get_knowledge("Manual") is docs
    assert Agent.from_dict(agent.to_dict(), registry=registry).knowledge is docs
    restored = Team.from_dict(team.to_dict(), registry=registry, strict=True)
    assert restored.knowledge is docs and restored.members[0].knowledge is docs
    assert docs.get_tools(page_results=True, transport="mcp")[0].annotations["readOnlyHint"]
    assert docs.filesystem.tools(transport="mcp").functions["query_pages"].annotations["readOnlyHint"]


def test_reject_user_partitions_and_binding_table_collisions(db):
    from agno.fs import FileSystem
    from agno.fs.db import DbFileSystem

    files = FileSystem(
        DbFileSystem(db=db, table_name="pages", db_schema=db.db_schema), namespace="manual", user_scoped=True
    )
    for store in (files, files.partition("alice")):
        with pytest.raises(ValueError, match="shared"):
            DocsKnowledge(db=db, url=SITE, page_store=store)
    with pytest.raises(ValueError, match="distinct"):
        DocsKnowledge(
            db=db,
            url=SITE,
            page_store=files.partition(None),
            vector_db=PgVector(db=db, table_name="pages_knowledge", schema=db.db_schema),
        )


def test_subpath_root_and_same_origin_default_port(db, monkeypatch):
    docs = DocsKnowledge(db=db, url="https://docs.example.org:443/guide/")
    index = "- [Home](https://docs.example.org/guide)\n- [Agent](https://docs.example.org:443/guide/agent.md)"
    monkeypatch.setattr(PageSource, "fetch", lambda *args: index)
    source = PageSource(docs.index_url, docs.public_url, WorkBudget(3))
    pages = source.discover()
    assert source.complete and pages["/agent.md"].url == SITE + "/agent.md"
    assert pages["/index.md"].url == SITE + "/index.md"
    assert pages["/index.md"].citation_url == SITE + "/"


def test_agentos_rejects_manual_mutations_before_scheduling(db, monkeypatch):
    from unittest.mock import AsyncMock

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agno.os.routers.knowledge import knowledge as routes

    docs = DocsKnowledge(db=db, url=SITE)
    process = AsyncMock()
    monkeypatch.setattr(routes, "process_content", process)
    app = FastAPI()
    app.include_router(routes.get_knowledge_router([docs]))
    with TestClient(app) as client:
        for method, path, data in [
            ("POST", "content", {"text_content": "manual upload"}),
            ("POST", "remote-content", {"config_id": "github", "path": "README.md"}),
            ("PATCH", "content/page-id", {"name": "manual edit"}),
            ("POST", "content/page-id/refresh", {}),
            ("DELETE", "content/page-id", {}),
            ("DELETE", "content", {}),
        ]:
            response = client.request(method, "/knowledge/" + path, data=data)
            assert response.status_code == 400 and "synchronization" in response.json()["detail"]
    process.assert_not_called()


@pytest.mark.asyncio
async def test_setup_waits_for_a_worker_across_collections(db, monkeypatch):
    import asyncio
    import threading

    from agno.knowledge.page._coordinator import PageCoordinator

    started = threading.Barrier(3)
    release = threading.Event()
    calls = []

    def setup(self, *, budget):
        calls.append(self.knowledge.id)
        if self.knowledge.id != "third":
            started.wait(timeout=5)
            assert release.wait(10)
        self.knowledge._page_ready = True

    monkeypatch.setattr(PageCoordinator, "setup", setup)
    first, second, third = [DocsKnowledge(db=db, id=name, url=SITE) for name in ("first", "second", "third")]
    running = [asyncio.create_task(first.asetup()), asyncio.create_task(second.asetup())]
    try:
        await asyncio.to_thread(started.wait, 5)
        queued = asyncio.create_task(third.asetup())
        await asyncio.sleep(0)
        assert not queued.done() and "third" not in calls
    finally:
        release.set()
        await asyncio.gather(*running)
    await queued
    assert third._page_ready and calls.count("third") == 1


def test_rejected_setup_submission_preserves_ready_instance(db, monkeypatch):
    from agno.knowledge.docs import _SETUP_EXECUTOR

    docs = DocsKnowledge(db=db, url=SITE)
    docs._page_ready = True

    def reject(*args, **kwargs):
        raise RuntimeError("submission rejected")

    monkeypatch.setattr(_SETUP_EXECUTOR, "submit", reject)
    with pytest.raises(RuntimeError, match="submission rejected"):
        docs.setup()
    assert docs._page_ready
    docs._ensure_page_setup()


@pytest.mark.parametrize("mode", ["transaction", "statement"])
def test_page_storage_rejects_incompatible_endpoint_before_setup(mode):
    from agno.db.postgres import create_postgres_engine

    engine = create_postgres_engine("postgresql://user:secret@localhost:5432/db", pooler_mode=mode)
    event.listen(engine, "do_connect", lambda *args: pytest.fail("attempted page setup"))
    database = PostgresDb(db_engine=engine)
    with pytest.raises(ValueError, match="direct or session-pooled") as error:
        DocsKnowledge(db=database, url=SITE)
    assert "secret" not in str(error.value)
    engine.dispose()


def test_saved_page_context_bounds_sync_setup_wait(db, monkeypatch):
    from unittest.mock import Mock

    from agno.knowledge.page import SearchHit, SearchResult

    docs = DocsKnowledge(db=db, url=SITE)
    pending = Mock()
    pending.result.side_effect = TimeoutError()
    monkeypatch.setattr(docs, "_start_setup", lambda **kwargs: pending)
    hit = SearchHit(
        path="/a.md", url=SITE + "/a", title="A", revision="r", content="old excerpt", score=1.0, rank=1, chunk_id="c"
    )
    saved = SearchResultFormat().format(SearchResult(results=(hit,)))
    evidence = docs.context(expansion_timeout=0.05).expand(saved)
    assert 0 < pending.result.call_args.kwargs["timeout"] <= 0.05
    pending.cancel.assert_not_called()
    assert evidence.pages[0].unavailable and "old excerpt" in evidence.render()


def test_storage_names_are_independent_and_keep_native_defaults(db):
    import hashlib

    key = hashlib.sha256(b"manual").hexdigest()[:32]
    defaults = DocsKnowledge(id="manual", db=db, url=SITE)
    assert defaults.page_store.namespace == "docs-" + key
    assert defaults.page_store.backend.table_name == "agno_docs_files"
    assert defaults.vector_db.table_name == "docs_" + key

    embedder = OpenAIEmbedder(dimensions=512)
    planner = PageSearchConfig(enable_seqscan=False)
    docs = DocsKnowledge(
        id="manual",
        db=db,
        url=SITE,
        namespace="Product Docs",
        files_table="manual_files",
        vectors_table="manual_vectors",
        embedder=embedder,
        page_search=planner,
    )
    store, vector = docs.page_store, docs.vector_db
    assert store.namespace == "product%20docs"
    assert store.backend.table_name == "manual_files" and vector.table_name == "manual_vectors"
    assert store.backend.db_schema == vector.schema == db.db_schema == "manuals"
    assert store.backend.db_engine is vector.db_engine is db.db_engine
    assert store.max_file_bytes == 4 * 1024**2 and store.max_namespace_bytes == 256 * 1024**2
    assert vector.search_type == SearchType.hybrid and vector.vector_index.ef_search == 200
    assert vector.embedder is embedder and docs._pages().search_config is planner

    partial = DocsKnowledge(id="manual", db=db, url=SITE, files_table="custom")
    assert partial.page_store.namespace == defaults.page_store.namespace
    assert partial.vector_db.table_name == defaults.vector_db.table_name
    assert partial.page_store.backend.table_name == "custom"
    assert DocsKnowledge(db=db, url=SITE, page_store=store, vectors_table="other").page_store is store
    assert DocsKnowledge(db=db, url=SITE, namespace="other", vector_db=vector).vector_db is vector
    for option in ("namespace", "files_table"):
        with pytest.raises(ValueError, match="page_store"):
            DocsKnowledge(db=db, url=SITE, page_store=store, **{option: "custom"})
    with pytest.raises(ValueError, match="vector_db"):
        DocsKnowledge(db=db, url=SITE, vector_db=vector, vectors_table="custom")


@pytest.mark.parametrize(
    "options",
    [
        {"namespace": " "},
        {"namespace": "{user_id}"},
        {"files_table": "x" * 54},
        {"files_table": "schema.files"},
        {"files_table": 123},
        {"vectors_table": ["invalid"]},
        {"vectors_table": "unsafe-name"},
        {"vectors_table": ""},
        {"files_table": "same", "vectors_table": "same"},
        {"vectors_table": "agno_docs_files_knowledge"},
    ],
)
def test_invalid_storage_names(db, options):
    with pytest.raises(ValueError):
        DocsKnowledge(db=db, url=SITE, **options)
