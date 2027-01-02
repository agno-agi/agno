"""Real transaction tests; each module owns a disposable local database."""

import os
from contextlib import ExitStack
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from agno.db.postgres import PostgresDb
from agno.fs import FileSystem
from agno.fs.errors import InvalidPathError
from agno.knowledge.embedder.base import Embedder
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.page import PageChanged, PageError
from agno.knowledge.page._source import PageSource
from agno.vectordb.pgvector import PgVector

pytestmark = pytest.mark.skipif(not os.getenv("AGNO_PAGE_TEST_DB_URL"), reason="requires isolated local PostgreSQL")


class RecordingEmbedder(Embedder):
    dimensions = 3

    def __init__(self):
        super().__init__(dimensions=3)
        self.calls = []
        self.fail = False

    def get_embedding(self, text, *, timeout=30):
        self.calls.append(text)
        if self.fail:
            raise RuntimeError("secret provider diagnostic")
        return [1.0, 0.5, 0.2]


@pytest.fixture(scope="module")
def engine():
    url = make_url(os.environ["AGNO_PAGE_TEST_DB_URL"])
    assert url.host in ("127.0.0.1", "localhost", "::1")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    name = "agno_pages_" + uuid4().hex[:12]
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    db_engine = create_engine(url.set(database=name), connect_args={"connect_timeout": 3})
    with db_engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    try:
        yield db_engine
    finally:
        db_engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def corpus(engine, monkeypatch):
    namespace = "test-" + uuid4().hex[:8]
    db = PostgresDb(db_engine=engine)
    embedder = RecordingEmbedder()
    vector = PgVector(db_engine=engine, table_name="page_vectors", embedder=embedder)
    knowledge = Knowledge(
        contents_db=db,
        page_store=FileSystem(
            db, namespace=namespace, max_file_bytes=4 * 1024 * 1024, max_namespace_bytes=256 * 1024 * 1024
        ),
        vector_db=vector,
    )
    knowledge.setup()
    site = {
        "https://docs.example.com/llms.txt": "- [Agent](https://docs.example.com/agent.md)",
        "https://docs.example.com/agent.md": "# Agent\n\nUse Agent with tools.\n\n```python\nAgent(tools=[])\n```\n",
    }

    def fetch(self, url, max_bytes):
        return site[url]

    monkeypatch.setattr(PageSource, "fetch", fetch)
    return knowledge, embedder, site


def test_redirected_aliases_are_skipped_not_failed_and_pruned(corpus, monkeypatch):
    """A listed page that now redirects elsewhere is an alias: skipped, never a failure, and pruned."""
    from agno.knowledge.page import PageMoved

    knowledge, _, site = corpus
    url = "https://docs.example.com/llms.txt"
    alias = "https://docs.example.com/old-agent.md"
    site[url] += f"\n- [Old agent]({alias})"
    site[alias] = "# Old agent\n\nServed before it moved.\n"
    assert knowledge.sync_pages(url=url).updated == 2
    assert "/old-agent.md" in [page.path for page in knowledge.list_pages().pages]

    served = PageSource.fetch

    def fetch(self, page_url, max_bytes):
        if page_url == alias:
            raise PageMoved("https://github.com/org/repo/blob/main/CHANGELOG.md")
        return served(self, page_url, max_bytes)

    monkeypatch.setattr(PageSource, "fetch", fetch)
    report = knowledge.sync_pages(url=url)
    assert report.status == "completed" and report.failed == 0 and not report.errors
    assert report.skipped == 1 and report.skipped_paths == ("/old-agent.md",)
    assert report.deleted == 1  # the alias stored by the earlier sync is pruned
    assert [page.path for page in knowledge.list_pages().pages] == ["/agent.md"]


def warm_search_pool(knowledge, count):
    # Parallel optional work reuses pooled connections; cold work falls back to
    # the parent's snapshot instead of adding an unbounded transport handshake.
    with ExitStack() as stack:
        for _ in range(count):
            stack.enter_context(knowledge._page_engine.connect())


@pytest.mark.parametrize("asynchronous", [False, True])
def test_documentation_transform_publishes_normalized_text_and_reuses_embeddings(corpus, asynchronous):
    import asyncio

    from agno.knowledge.reader.utils.mdx import DocumentationMarkdown

    knowledge, embedder, site = corpus
    raw = '# Agent\n\n<Steps>\n<Step title="Configure">\nSet API\\_KEY &amp; tools.\n</Step>\n</Steps>\n'
    site["https://docs.example.com/agent.md"] = raw
    transform = DocumentationMarkdown(profile="fumadocs")
    kwargs = dict(url="https://docs.example.com/llms.txt", transform=transform, index_version="docs-v1")

    def sync():
        return asyncio.run(knowledge.async_sync_pages(**kwargs)) if asynchronous else knowledge.sync_pages(**kwargs)

    assert sync().updated == 1
    page = knowledge.read_full_page("/agent.md")
    assert page == transform(raw, path="/agent.md")
    assert "API_KEY & tools" in page and "<Step" not in page
    calls = list(embedder.calls)
    assert calls and all("<Step" not in text for text in calls)
    assert sync().updated == 0
    assert embedder.calls == calls


@pytest.mark.parametrize("tuned", [False, True])
@pytest.mark.parametrize("plan_mode", [None, "force_custom_plan"])
def test_search_tuning_honors_hnsw_and_operator_defaults_without_leaking(corpus, tuned, plan_mode):
    from sqlalchemy import event

    from agno.knowledge.page import PageSearchConfig
    from agno.vectordb.pgvector.index import HNSW

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    knowledge.vector_db.vector_index = HNSW(ef_search=73)
    knowledge.page_search = PageSearchConfig(plan_cache_mode=plan_mode)
    if tuned:
        knowledge.page_search = PageSearchConfig(
            plan_cache_mode=plan_mode,
            enable_seqscan=False,
            parallel_setup_cost=0,
            parallel_tuple_cost=0,
            max_parallel_workers_per_gather=4,
            min_parallel_table_scan_size=0,
        )
    operator = {
        "enable_seqscan": "on",
        "parallel_setup_cost": "123",
        "parallel_tuple_cost": "0.37",
        "max_parallel_workers_per_gather": "1",
        "min_parallel_table_scan_size": "64kB",
        "plan_cache_mode": "auto",
        "hnsw.ef_search": "41",
    }
    observed = []
    with ExitStack() as stack:
        for _ in range(knowledge._page_engine.pool.size()):
            conn = stack.enter_context(knowledge._page_engine.connect())
            for name, value in operator.items():
                conn.execute(text("SELECT set_config(:name, :value, false)"), {"name": name, "value": value})
            conn.commit()

    def capture(conn, cursor, statement, parameters, context, many):
        if "WITH by_vector AS" in statement:
            observed.append(
                {
                    name: conn.execute(text("SELECT current_setting(:name)"), {"name": name}).scalar_one()
                    for name in operator
                }
            )

    event.listen(knowledge._page_engine, "before_cursor_execute", capture)
    try:
        assert knowledge.search_pages("Agent").results
        expected = {**operator, "hnsw.ef_search": "73", "plan_cache_mode": plan_mode or operator["plan_cache_mode"]}
        if tuned:
            expected.update(
                enable_seqscan="off",
                parallel_setup_cost="0",
                parallel_tuple_cost="0",
                max_parallel_workers_per_gather="4",
                min_parallel_table_scan_size="0",
            )
        assert observed == [expected]
        with knowledge._page_engine.connect() as conn:
            assert {
                name: conn.execute(text("SELECT current_setting(:name)"), {"name": name}).scalar_one()
                for name in operator
            } == operator
    finally:
        event.remove(knowledge._page_engine, "before_cursor_execute", capture)
        knowledge._page_engine.dispose()


def test_custom_plan_can_use_the_namespace_partial_hnsw_index(corpus):
    import json

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    coordinator = knowledge._pages()
    index = list(coordinator._search_indexes())[1][1]
    name = "page_plan_" + uuid4().hex[:8]
    with knowledge._page_engine.begin() as conn:
        conn.execute(text("SET LOCAL enable_seqscan=off"))
        conn.execute(
            text(
                f"PREPARE {name}(text, vector) AS SELECT id FROM {coordinator._vector_name} "
                "WHERE meta_data->>'namespace'=$1 ORDER BY embedding <=> $2 LIMIT 200"
            )
        )
        try:
            # The namespace is generated by the test fixture, not external SQL input.
            explain = f"EXPLAIN (FORMAT JSON) EXECUTE {name}('{coordinator.namespace}', '[1,0.5,0.2]')"
            conn.execute(text("SET LOCAL plan_cache_mode=force_generic_plan"))
            generic = conn.execute(text(explain)).scalar_one()
            conn.execute(text("SET LOCAL plan_cache_mode=force_custom_plan"))
            custom = conn.execute(text(explain)).scalar_one()
            assert index not in json.dumps(generic) and index in json.dumps(custom)
            print("NAMESPACE_PLANS", json.dumps({"generic": generic, "custom": custom}), flush=True)
        finally:
            conn.execute(text(f"DEALLOCATE {name}"))


def test_cold_optional_search_uses_parent_snapshot_without_losing_queries(corpus, monkeypatch):
    from threading import BoundedSemaphore

    from sqlalchemy import event

    import agno.knowledge.page._coordinator as pages

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    knowledge._page_engine.dispose()
    connections = []

    def capture(conn, cursor, statement, parameters, context, many):
        if "WITH by_vector AS" in statement:
            connections.append(id(conn.connection.driver_connection))

    event.listen(knowledge._page_engine, "before_cursor_execute", capture)
    try:
        actual = knowledge.search_pages("Agent", alternatives=["tools", "configuration"])
    finally:
        event.remove(knowledge._page_engine, "before_cursor_execute", capture)
    assert actual.results and not actual.partial
    assert len(connections) == 3 and len(set(connections)) == 1
    monkeypatch.setattr(pages, "_PARALLEL_SEARCHES", BoundedSemaphore(0))
    assert actual == knowledge.search_pages("Agent", alternatives=["tools", "configuration"])


def test_first_setup_serializes_until_required_schema_is_committed(engine):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import event

    from agno.db.postgres._bounded import bounded_engine

    suffix = uuid4().hex[:8]
    db = PostgresDb(db_engine=engine, knowledge_table="init_catalog_" + suffix)
    vector = PgVector(db_engine=engine, table_name="init_vectors_" + suffix, embedder=RecordingEmbedder())
    first = Knowledge(content_db=db, vector_db=vector, page_store=FileSystem(db, namespace="init-" + suffix))
    second = Knowledge(content_db=db, vector_db=vector, page_store=FileSystem(db, namespace="init-" + suffix))
    first._page_engine = bounded_engine(engine, capacity=8)
    entered, release = threading.Event(), threading.Event()

    def hold(conn, cursor, statement, parameters, context, many):
        if "ADD COLUMN IF NOT EXISTS _agno_page_tsv" in statement:
            entered.set()
            assert release.wait(5)

    event.listen(first._page_engine, "before_cursor_execute", hold)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            one = pool.submit(first.setup)
            assert entered.wait(3)
            two = pool.submit(second.setup)
            try:
                time.sleep(0.1)
                assert not two.done() and not getattr(second, "_page_ready", False)
            finally:
                release.set()
            one.result(timeout=5)
            two.result(timeout=5)
        assert first._page_ready and second._page_ready
        assert second.list_pages().pages == ()
    finally:
        release.set()
        event.remove(first._page_engine, "before_cursor_execute", hold)
        first._page_engine.dispose()
        if hasattr(second, "_page_engine"):
            second._page_engine.dispose()


def test_initialized_setup_repairs_missing_index_and_rejects_wrong_definition(corpus):
    knowledge, _, _ = corpus
    coordinator = knowledge._pages()
    schema, name, table, _ = next(coordinator._search_indexes())
    with knowledge._page_engine.begin() as conn:
        conn.execute(text(f'DROP INDEX "{schema}"."{name}"'))
    second = Knowledge(
        content_db=knowledge.content_db,
        vector_db=knowledge.vector_db,
        page_store=FileSystem(knowledge.content_db, namespace=knowledge.page_store.namespace),
    )
    try:
        second.setup()
        assert second._page_ready
        with second._page_engine.begin() as conn:
            conn.execute(text(f'DROP INDEX "{schema}"."{name}"'))
            conn.execute(text(f'CREATE INDEX "{name}" ON {table} (id)'))
        third = Knowledge(
            content_db=knowledge.content_db,
            vector_db=knowledge.vector_db,
            page_store=FileSystem(knowledge.content_db, namespace=knowledge.page_store.namespace),
        )
        try:
            with pytest.raises(ValueError, match="incompatible_page_search_index"):
                third.setup()
            assert not getattr(third, "_page_ready", False)
        finally:
            third._page_engine.dispose()
    finally:
        with second._page_engine.begin() as conn:
            conn.execute(text(f'DROP INDEX "{schema}"."{name}"'))
        knowledge.setup()
        second._page_engine.dispose()


def test_atomic_publication_failed_refresh_and_reconciliation(corpus, monkeypatch, caplog):
    knowledge, embedder, site = corpus
    url = "https://docs.example.com/llms.txt"
    report = knowledge.sync_pages(url=url)
    assert report.updated == 1 and report.status == "completed"
    before = knowledge.read_page("/agent")
    count = len(embedder.calls)
    assert knowledge.sync_pages(url=url).status == "unchanged"
    assert len(embedder.calls) == count
    assert knowledge.search_pages("Agent").results[0].revision == before.revision
    assert knowledge.grep_pages("Agent(tools").matches[0].line_number == 6
    assert knowledge.retrieve("Agent", user_id="a-reader")[0].meta_data["revision"] == before.revision
    site["https://docs.example.com/agent.md"] += "\nNew revision.\n"
    original = knowledge.vector_db._replace_page_on

    def fail_after_vector_write(conn, content_id, records):
        original(conn, content_id, records)
        raise RuntimeError("late vector batch failure")

    monkeypatch.setattr(knowledge.vector_db, "_replace_page_on", fail_after_vector_write)
    with caplog.at_level("WARNING", logger="agno"):
        report = knowledge.sync_pages(url=url)
    assert report.status == "partial" and report.failed == 1
    assert report.failed_paths == ("/agent.md",)
    assert "Page sync failed for /agent.md (RuntimeError: late vector batch failure)" in caplog.text
    assert knowledge.read_page("/agent") == before
    page = knowledge.list_pages().pages[0]
    assert knowledge.contents_db.get_knowledge_content(page.content_id).status == "failed"
    assert knowledge.search_pages("Agent").results[0].revision == before.revision
    monkeypatch.setattr(knowledge.vector_db, "_replace_page_on", original)
    assert knowledge.sync_pages(url=url).updated == 1
    with pytest.raises(PageChanged):
        knowledge.read_page("/agent", revision=before.revision)
    knowledge.page_store.write("agent.md", "unauthorized direct modification")
    with pytest.raises(PageError):
        knowledge.read_page("/agent")
    assert knowledge.sync_pages(url=url).updated == 1
    assert "New revision" in knowledge.read_page("/agent").text


def test_unicode_pagination_and_listing_revision(corpus):
    knowledge, _, site = corpus
    site["https://docs.example.com/agent.md"] = "# Unicode\n\n" + ('\\"é😀\n' * 10000)
    assert knowledge.sync_pages(url="https://docs.example.com/llms.txt").updated == 1
    parts, offset = [], 0
    while True:
        result = knowledge.read_page("/agent", offset=offset, max_chars=24000)
        assert len(result.model_dump_json().encode()) <= 24000
        parts.append(result.text)
        if result.next_offset is None:
            break
        assert result.next_offset > offset
        offset = result.next_offset
    assert "".join(parts) == site["https://docs.example.com/agent.md"]


def test_listing_byte_budget_recovers_every_page_with_large_unicode_metadata(corpus):
    knowledge, _, site = corpus
    url = "https://docs.example.com/llms.txt"
    paths = [f"/section/page-{index:03}.md" for index in range(40)]
    site[url] = "\n".join(f"- [Page](https://docs.example.com{path})" for path in paths)
    for path in paths:
        site["https://docs.example.com" + path] = "# " + ('标题 😀 \\"' * 80) + "\n\nPage body.\n"
    assert knowledge.sync_pages(url=url).updated == len(paths)
    cursor, recovered = None, []
    while True:
        result = knowledge.list_pages(prefix="/section/", cursor=cursor, limit=200)
        assert len(result.model_dump_json().encode()) <= 24000
        assert result.pages and not result.restart_required
        recovered.extend(page.path for page in result.pages)
        cursor = result.next_cursor
        if cursor is None:
            break
    assert recovered == paths
    assert knowledge.read_page("/section/page-010").text == site["https://docs.example.com/section/page-010.md"]


def test_initial_failure_and_incomplete_discovery_do_not_prune(corpus):
    knowledge, embedder, site = corpus
    url = "https://docs.example.com/llms.txt"
    embedder.fail = True
    failed = knowledge.sync_pages(url=url)
    assert failed.failed == 1 and failed.failed_paths == ("/agent.md",)
    assert knowledge.list_pages().pages == ()
    embedder.fail = False
    recovered = knowledge.sync_pages(url=url)
    assert recovered.updated == 1 and recovered.failed_paths == ()
    site[url] += "\n- [Missing](https://docs.example.com/_llms/missing.md)"
    assert knowledge.sync_pages(url=url).status == "partial"
    assert knowledge.read_page("/agent").text
    with pytest.raises(ValueError):
        knowledge.insert(text_content="must not bypass coordinator")


@pytest.mark.parametrize("asynchronous", [False, True])
def test_public_discovery_validation_preserves_publication_and_releases_lock(corpus, engine, monkeypatch, asynchronous):
    import asyncio

    from sqlalchemy import func, select

    knowledge, embedder, site = corpus
    url = "https://docs.example.com/llms.txt"
    for index in range(3):
        site[url] += f"\n- [Extra](https://docs.example.com/extra-{index}.md)"
        site[f"https://docs.example.com/extra-{index}.md"] = f"# Extra {index}\n\nPublished evidence."
    assert knowledge.sync_pages(url=url).updated == 4
    coordinator = knowledge._pages()
    pages = knowledge.list_pages()
    bodies = [knowledge.read_page(page.path) for page in pages.pages]
    vector = knowledge.vector_db.table

    def stored_state():
        with engine.connect() as conn:
            return (
                conn.execute(select(coordinator.catalog).where(coordinator._predicate())).mappings().all(),
                conn.execute(
                    select(func.row_to_json(vector.table_valued()))
                    .where(vector.c.content_id.in_([page.content_id for page in pages.pages]))
                    .order_by(vector.c.id)
                )
                .scalars()
                .all(),
                conn.execute(
                    select(coordinator.binding).where(coordinator.binding.c.namespace == coordinator.namespace)
                )
                .mappings()
                .one(),
            )

    before = stored_state()
    # A neighboring namespace must not inflate the published count.
    other = Knowledge(
        contents_db=knowledge.contents_db,
        vector_db=knowledge.vector_db,
        page_store=FileSystem(knowledge.contents_db, namespace="neighbor-" + uuid4().hex[:8]),
    )
    other.setup()
    assert other.sync_pages(url=url).updated == 4
    other._page_engine.dispose()
    site[url] = "- [Agent](https://docs.example.com/agent.md)"
    site["https://docs.example.com/agent.md"] += "\nMust not publish on rejection."
    fetched = []

    def fetch(self, url, max_bytes):
        fetched.append(url)
        return site[url]

    monkeypatch.setattr(PageSource, "fetch", fetch)
    calls = len(embedder.calls)

    def reject(discovered, published):
        assert (discovered, published) == (1, 4)
        with engine.connect() as conn:
            acquired = conn.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": coordinator.lock_key}
            ).scalar_one()
            if acquired:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": coordinator.lock_key})
            assert not acquired, "validation must hold the namespace writer lock"
        raise ValueError("index rejected by product policy")

    def run(callback):
        if asynchronous:
            return asyncio.run(knowledge.async_sync_pages(url=url, validate_discovery=callback))
        return knowledge.sync_pages(url=url, validate_discovery=callback)

    with pytest.raises(ValueError, match="index rejected by product policy"):
        run(reject)
    assert fetched == [url] and len(embedder.calls) == calls
    assert stored_state() == before
    assert knowledge.list_pages() == pages
    assert [knowledge.read_page(page.path) for page in pages.pages] == bodies
    with engine.connect() as conn:
        assert (
            conn.execute(
                select(coordinator.catalog.c.status).where(
                    coordinator.catalog.c.type == "source",
                    coordinator.catalog.c.metadata["_agno"]["namespace"].astext == coordinator.namespace,
                )
            ).scalar_one()
            == "failed"
        )
        assert conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": coordinator.lock_key}).scalar_one()
        conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": coordinator.lock_key})
    report = run(lambda discovered, published: None)
    assert (report.updated, report.deleted, report.status) == (1, 3, "completed")
    assert knowledge.read_page("/agent").text == site["https://docs.example.com/agent.md"]


@pytest.mark.parametrize("invalid", ["boolean", "coroutine", "noncallable"])
def test_discovery_validation_rejects_invalid_callbacks_before_page_work(corpus, invalid):
    import inspect

    knowledge, embedder, _ = corpus
    coroutine = None

    async def asynchronous_check():
        return None

    if invalid == "coroutine":
        coroutine = asynchronous_check()

        def callback(discovered, published):
            return coroutine

    elif invalid == "boolean":

        def callback(discovered, published):
            return False

    else:
        callback = False
    with pytest.raises(ValueError, match="validate_discovery must"):
        knowledge.sync_pages(url="https://docs.example.com/llms.txt", validate_discovery=callback)
    assert not embedder.calls and not knowledge.list_pages().pages
    if coroutine is not None:
        assert inspect.getcoroutinestate(coroutine) == inspect.CORO_CLOSED


@pytest.mark.parametrize("failure", ["empty", "incomplete", "page"])
def test_accepting_discovery_validation_does_not_bypass_other_pruning_guards(corpus, failure):
    from agno.knowledge.page import SyncFailed

    knowledge, _, site = corpus
    url = "https://docs.example.com/llms.txt"
    original_index = site[url]
    site[url] += "\n- [Keep](https://docs.example.com/keep.md)"
    site["https://docs.example.com/keep.md"] = "# Keep\n\nPublished evidence."
    assert knowledge.sync_pages(url=url).updated == 2
    before = knowledge.list_pages()
    site[url] = original_index
    if failure == "empty":
        site[url] = ""
    elif failure == "incomplete":
        site[url] += "\n- [Missing](https://docs.example.com/_llms/missing.md)"
    else:
        del site["https://docs.example.com/agent.md"]
    if failure == "empty":
        with pytest.raises(SyncFailed):
            knowledge.sync_pages(url=url, validate_discovery=lambda discovered, published: None)
    else:
        report = knowledge.sync_pages(url=url, validate_discovery=lambda discovered, published: None)
        assert report.status == "partial" and report.deleted == 0
    assert knowledge.list_pages() == before


def test_namespaces_keep_hnsw_recall_and_legacy_search_scoped(corpus, monkeypatch):
    knowledge, embedder, site = corpus
    url = "https://docs.example.com/llms.txt"
    knowledge.sync_pages(url=url)
    monkeypatch.setattr(embedder, "get_embedding", lambda query, *, timeout: [1.0, 0.0, 0.0])
    other = Knowledge(
        contents_db=knowledge.contents_db,
        vector_db=knowledge.vector_db,
        page_store=FileSystem(knowledge.contents_db, namespace="neighbor-" + uuid4().hex[:8]),
    )
    other.setup()
    site[url] = "- [Other](https://docs.example.com/other.md)"
    site["https://docs.example.com/other.md"] = "\n\n".join(
        "## Other " + str(index) + "\n\nOther corpus prose." for index in range(1000)
    )
    assert other.sync_pages(url=url).updated == 1
    for _ in range(8):  # Includes the driver's server-side preparation threshold.
        assert [hit.path for hit in knowledge.search_pages("zzzzzzzz").results] == ["/agent.md"]
    assert all(item.meta_data["path"] == "/agent.md" for item in knowledge.search("zzzzzzzz"))
    other._page_engine.dispose()


def test_metadata_updates_skip_embedding_and_mutation_bypasses_fail(corpus):
    knowledge, embedder, site = corpus
    url = "https://docs.example.com/llms.txt"
    knowledge.sync_pages(url=url)
    page = knowledge.list_pages().pages[0]
    before = len(embedder.calls)
    site[url] = "- [Renamed](https://docs.example.com/agent.md)"
    assert knowledge.sync_pages(url=url).updated == 1
    assert len(embedder.calls) == before
    assert knowledge.read_page("/agent").title == "Renamed"
    with pytest.raises(ValueError):
        from agno.knowledge.content import Content

        knowledge.patch_content(Content(id=page.content_id, metadata={"unsafe": True}))
    assert knowledge.read_page("/agent").revision == page.revision


def test_bounded_pool_preserves_credentials_and_connection_hooks(engine):
    from sqlalchemy import event

    from agno.db.postgres._bounded import bounded_engine

    configured = create_engine(engine.url.set(password=None), connect_args={"password": engine.url.password})

    @event.listens_for(configured, "connect")
    def setup_connection(dbapi_connection, connection_record):
        dbapi_connection.execute("SET application_name='page-configured-hook'")
        dbapi_connection.commit()

    bounded = bounded_engine(configured, capacity=1)
    try:
        with bounded.connect() as conn:
            assert conn.execute(text("SHOW application_name")).scalar_one() == "page-configured-hook"
            assert conn.execute(text("SHOW statement_timeout")).scalar_one() == "30s"
        with configured.connect() as conn:
            assert conn.execute(text("SHOW statement_timeout")).scalar_one() == "0"
    finally:
        bounded.dispose()
        configured.dispose()


def test_two_embedding_pages_and_concurrent_syncs_keep_one_writer(corpus, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import event

    knowledge, embedder, site = corpus
    base = "https://docs.example.com"
    site[base + "/llms.txt"] += "\n- [Second](" + base + "/second.md)"
    site[base + "/second.md"] = "# Second\n\nA second complete page.\n"
    barrier = threading.Barrier(2)
    embedding_threads, database_threads = set(), set()
    validation_counts = []

    def validate(discovered, published):
        validation_counts.append((discovered, published))

    def embed(content, *, timeout):
        embedding_threads.add(threading.get_ident())
        barrier.wait(timeout=3)
        return [1.0, 0.5, 0.2]

    def statement(*args):
        database_threads.add(threading.get_ident())

    monkeypatch.setattr(embedder, "get_embedding", embed)
    event.listen(knowledge._page_engine, "before_cursor_execute", statement)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(knowledge.sync_pages, url=base + "/llms.txt", validate_discovery=validate) for _ in range(2)
            ]
            reports = [future.result(timeout=10) for future in futures]
        assert sorted(report.updated for report in reports) == [0, 2]
        assert len(embedding_threads) == 2
        assert not embedding_threads & database_threads
        assert len(knowledge.list_pages().pages) == 2
        assert validation_counts == [(2, 0), (2, 2)]
    finally:
        event.remove(knowledge._page_engine, "before_cursor_execute", statement)


def test_same_revision_commit_acknowledgement_and_atomic_deletion(corpus, monkeypatch):
    knowledge, _, site = corpus
    base = "https://docs.example.com"
    site[base + "/llms.txt"] += "\n- [Keep](" + base + "/keep.md)"
    site[base + "/keep.md"] = "# Keep\n\nThis page stays published.\n"
    assert knowledge.sync_pages(url=base + "/llms.txt").updated == 2
    before = knowledge.read_page("/agent")
    coordinator = knowledge._pages()
    monkeypatch.setattr(knowledge, "_pages", lambda: coordinator)
    original = coordinator.engine.dialect.do_commit
    lose_ack = {"publication": True, "delete": False}

    def commit(connection):
        original(connection)
        if lose_ack["publication"] and coordinator._pending_publication is not None:
            lose_ack["publication"] = False
            raise RuntimeError("simulated lost acknowledgement after actual COMMIT")
        if lose_ack["delete"]:
            lose_ack["delete"] = False
            raise RuntimeError("simulated lost deletion acknowledgement")

    monkeypatch.setattr(coordinator.engine.dialect, "do_commit", commit)
    report = knowledge.sync_pages(url=base + "/llms.txt", reindex=True)
    assert report.updated == 1 and report.unknown == 0 and report.status == "partial"
    assert knowledge.read_page("/agent").revision == before.revision
    assert "sync_connection_lost" in report.errors
    assert knowledge.sync_pages(url=base + "/llms.txt").status == "unchanged"

    site[base + "/llms.txt"] = "- [Keep](" + base + "/keep.md)"
    delete_file = coordinator.backend._delete_on

    def fail_after_file_delete(conn, namespace, path):
        delete_file(conn, namespace, path)
        raise RuntimeError("late deletion failure")

    monkeypatch.setattr(coordinator.backend, "_delete_on", fail_after_file_delete)
    report = knowledge.sync_pages(url=base + "/llms.txt")
    assert report.failed == 1 and report.deleted == 0
    assert report.failed_paths == ("/agent.md",)
    assert knowledge.read_page("/agent").text == before.text
    assert any(hit.path == "/agent.md" for hit in knowledge.search_pages("Agent").results)

    def delete_with_lost_ack(conn, namespace, path):
        delete_file(conn, namespace, path)
        lose_ack["delete"] = True

    monkeypatch.setattr(coordinator.backend, "_delete_on", delete_with_lost_ack)
    report = knowledge.sync_pages(url=base + "/llms.txt")
    assert report.deleted == 1 and report.unknown == report.failed == 0
    assert report.status == "partial" and "sync_connection_lost" in report.errors
    assert [page.path for page in knowledge.list_pages().pages] == ["/keep.md"]
    assert knowledge.sync_pages(url=base + "/llms.txt").status == "unchanged"


def test_ignore_case_grep_uses_consistent_unicode_folding(corpus):
    knowledge, _, site = corpus
    site["https://docs.example.com/agent.md"] = "# Unicode\n\nİstanbul\nΟΣ\nAgent tools\n"
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    for query in ("İstanbul", "ΟΣ", "agent TOOLS"):
        result = knowledge.grep_pages(query, ignore_case=True)
        assert result.complete and len(result.matches) == 1
    assert knowledge.grep_pages("absent", ignore_case=True).matches == ()


def test_search_uses_readonly_snapshot_and_restores_transaction_settings(corpus):
    from sqlalchemy import event

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    statements, settings = [], []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)
        if "embedding <=>" in statement:
            settings.append(
                tuple(
                    conn.execute(
                        text(
                            "SELECT current_setting('transaction_read_only'), "
                            "current_setting('transaction_isolation'), current_setting('hnsw.ef_search')"
                        )
                    ).one()
                )
            )

    event.listen(knowledge._page_engine, "before_cursor_execute", capture)
    try:
        assert knowledge.search_pages("the and").results
    finally:
        event.remove(knowledge._page_engine, "before_cursor_execute", capture)
    assert settings == [("on", "repeatable read", str(knowledge.vector_db.vector_index.ef_search))]
    assert not any("SAVEPOINT" in statement for statement in statements)
    assert len(statements) == 5  # Four search statements and the test's settings inspection.
    with knowledge._page_engine.connect() as conn:
        assert conn.execute(text("SHOW transaction_read_only")).scalar_one() == "off"
        assert conn.execute(text("SHOW enable_seqscan")).scalar_one() == "on"
        assert conn.execute(text("SHOW parallel_setup_cost")).scalar_one() != "0"


def test_search_alternative_sql_failure_keeps_primary_snapshot(corpus, monkeypatch):
    from agno.knowledge.page import SearchUnavailable

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    coordinator = knowledge._pages()
    monkeypatch.setattr(knowledge, "_pages", lambda: coordinator)
    original = coordinator._hybrid_sql
    calls = []

    def sql():
        calls.append(None)
        return "SELECT 1 / 0" if len(calls) == 2 else original()

    monkeypatch.setattr(coordinator, "_hybrid_sql", sql)
    result = knowledge.search_pages("Agent", alternatives=["broken", "tools"])
    assert len(calls) == 3
    assert result.results and result.partial and result.warnings == ("alternative_unavailable",)
    monkeypatch.setattr(coordinator, "_hybrid_sql", lambda: "SELECT 1 / 0")
    with pytest.raises(SearchUnavailable):
        knowledge.search_pages("Agent", alternatives=["tools"])


def test_search_alternatives_share_revision_during_concurrent_publication(corpus):
    from sqlalchemy import event

    knowledge, _, site = corpus
    url = "https://docs.example.com/llms.txt"
    knowledge.sync_pages(url=url)
    before = knowledge.read_page("/agent")
    updated = []

    def publish(conn, cursor, statement, parameters, context, executemany):
        if "embedding <=>" in statement and not updated:
            updated.append(True)
            site["https://docs.example.com/agent.md"] += "\nA new published revision.\n"
            assert knowledge.sync_pages(url=url).updated == 1

    event.listen(knowledge._page_engine, "after_cursor_execute", publish)
    try:
        result = knowledge.search_pages("Agent", alternatives=["tools", "configured"])
    finally:
        event.remove(knowledge._page_engine, "after_cursor_execute", publish)
    assert updated and result.results and not result.partial
    assert {hit.revision for hit in result.results} == {before.revision}
    assert knowledge.read_page("/agent").revision != before.revision


def test_point_read_transfers_only_requested_unicode_slice(corpus, monkeypatch):
    knowledge, _, site = corpus
    body = "# Unicode\n\n" + '😀é中\\"\n' * 10000
    site["https://docs.example.com/agent.md"] = body
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    coordinator = knowledge._pages()
    monkeypatch.setattr(knowledge, "_pages", lambda: coordinator)
    original = coordinator._rows
    transferred = []

    def rows(*args, **kwargs):
        result = original(*args, **kwargs)
        transferred.extend((len(row.content), row.total_chars) for row in result)
        return result

    monkeypatch.setattr(coordinator, "_rows", rows)
    result = knowledge.read_page("/agent", offset=13, max_chars=19)
    assert result.text == body[13:32]
    assert result.next_offset == 32 and result.total_chars == len(body)
    assert transferred == [(19, len(body))]


def test_parallel_lexical_cutoff_preserves_serial_ties(corpus):
    knowledge, _, site = corpus
    site["https://docs.example.com/agent.md"] = "# Agent\n\n" + "\n\n".join(
        "## Section " + str(index) + "\n\nShared lexical match." for index in range(800)
    )
    assert knowledge.sync_pages(url="https://docs.example.com/llms.txt").updated == 1
    coordinator = knowledge._pages()
    params = {"namespace": coordinator.namespace, "tsquery": "'share'", "vector": "[1,0.5,0.2]"}
    # The serial bitmap scan is the established reference for ties at the
    # 200-candidate boundary. Compare the actual candidate IDs, not just scores.
    serial = (
        f"SELECT id FROM {coordinator._vector_name} WHERE meta_data->>'namespace'=:namespace "
        "AND _agno_page_tsv @@ CAST(:tsquery AS tsquery) "
        "ORDER BY ts_rank_cd(_agno_page_tsv, CAST(:tsquery AS tsquery)) DESC LIMIT 200"
    )
    parallel = coordinator._hybrid_sql().split(", candidates AS", 1)[0] + " SELECT id FROM by_keyword"
    with coordinator._snapshot() as conn:
        conn.execute(text("SET LOCAL enable_seqscan=off; SET LOCAL max_parallel_workers_per_gather=0"))
        expected = list(conn.execute(text(serial), params).scalars())
        assert len(expected) == 200
        conn.execute(
            text(
                "SET LOCAL max_parallel_workers_per_gather=2; SET LOCAL parallel_setup_cost=0; "
                "SET LOCAL parallel_tuple_cost=0; SET LOCAL min_parallel_table_scan_size=0; "
                "SET LOCAL min_parallel_index_scan_size=0"
            )
        )
        assert list(conn.execute(text(parallel), params).scalars()) == expected


@pytest.mark.asyncio
async def test_parallel_phrasings_share_one_snapshot_on_distinct_connections(corpus):
    from threading import Barrier

    from sqlalchemy import event

    knowledge, _, _ = corpus
    await knowledge.async_sync_pages(url="https://docs.example.com/llms.txt")
    warm_search_pool(knowledge, 3)
    rendezvous = Barrier(3)
    observed = []

    def inspect(conn, cursor, statement, parameters, context, executemany):
        if "embedding <=>" not in statement:
            return
        observed.append(
            (
                id(conn.connection.driver_connection),
                conn.execute(text("SELECT txid_current_snapshot()::text")).scalar_one(),
                conn.execute(text("SHOW transaction_read_only")).scalar_one(),
            )
        )
        rendezvous.wait(timeout=1)

    event.listen(knowledge._page_engine, "before_cursor_execute", inspect)
    try:
        result = await knowledge.asearch_pages("Agent", alternatives=["tools", "configuration"])
    finally:
        event.remove(knowledge._page_engine, "before_cursor_execute", inspect)
    assert result.results and not result.partial
    assert len({connection for connection, _, _ in observed}) == 3
    assert len({snapshot for _, snapshot, _ in observed}) == 1
    assert {readonly for _, _, readonly in observed} == {"on"}


def test_search_stays_available_when_parallel_admission_is_full(corpus, monkeypatch):
    from threading import BoundedSemaphore

    from sqlalchemy import event

    import agno.knowledge.page._coordinator as pages

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    monkeypatch.setattr(pages, "_PARALLEL_SEARCHES", BoundedSemaphore(0))
    connections = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        if "embedding <=>" in statement:
            connections.append(id(conn.connection.driver_connection))

    event.listen(knowledge._page_engine, "before_cursor_execute", capture)
    try:
        result = knowledge.search_pages("Agent", alternatives=["tools", "configuration"])
    finally:
        event.remove(knowledge._page_engine, "before_cursor_execute", capture)
    assert result.results and not result.partial
    assert len(connections) == 3 and len(set(connections)) == 1


@pytest.mark.asyncio
async def test_cancelled_parallel_search_retains_snapshot_and_admission_until_children_exit(corpus):
    import asyncio
    import threading

    from sqlalchemy import event

    import agno.knowledge.page._coordinator as pages

    knowledge, _, _ = corpus
    await knowledge.async_sync_pages(url="https://docs.example.com/llms.txt")
    warm_search_pool(knowledge, 2)
    entered, release = threading.Event(), threading.Event()

    def delay(conn, cursor, statement, parameters, context, executemany):
        if "embedding <=>" in statement and threading.current_thread().name.startswith("knowledge-query"):
            entered.set()
            release.wait(timeout=3)

    event.listen(knowledge._page_engine, "after_cursor_execute", delay)
    task = asyncio.create_task(knowledge.asearch_pages("Agent", alternatives=["tools"]))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert pages._PARALLEL_SEARCHES.acquire(blocking=False)
        try:
            assert not pages._PARALLEL_SEARCHES.acquire(blocking=False)
            assert knowledge._page_engine.pool.checkedout() >= 2
        finally:
            pages._PARALLEL_SEARCHES.release()
    finally:
        release.set()
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        for _ in range(100):
            if knowledge._page_engine.pool.checkedout() == 0:
                break
            await asyncio.sleep(0.01)
        event.remove(knowledge._page_engine, "after_cursor_execute", delay)
    assert knowledge._page_engine.pool.checkedout() == 0
    assert pages._PARALLEL_SEARCHES.acquire(blocking=False)
    assert pages._PARALLEL_SEARCHES.acquire(blocking=False)
    pages._PARALLEL_SEARCHES.release()
    pages._PARALLEL_SEARCHES.release()


def test_rrf_ties_keep_primary_query_order_at_result_limit(corpus, monkeypatch):
    from agno.knowledge.page._coordinator import PageCoordinator

    knowledge, _, _ = corpus

    def row(ident):
        return {
            "id": ident,
            "file_version": 1,
            "score": 0.8,
            "breadcrumb": ident,
            "content": ident,
            "page": {
                "filesystem_version": 1,
                "path": f"/{ident}.md",
                "url": f"https://docs.example.com/{ident}",
                "title": ident,
                "revision": "r",
            },
        }

    primary, alternative = row("z-primary"), row("a-alternative")
    monkeypatch.setattr(
        PageCoordinator, "_search_queries", lambda *args, **kwargs: [[primary, alternative], [alternative, primary]]
    )
    result = knowledge.search_pages("primary", alternatives=["alternative"], limit=1)
    assert [hit.path for hit in result.results] == ["/z-primary.md"]


def test_search_clipping_accounts_for_partial_warning_bytes(corpus, monkeypatch):
    from agno.knowledge.page import SearchHit, SearchResult, encoded_size
    from agno.knowledge.page._coordinator import PageCoordinator

    knowledge, _, _ = corpus
    hit = SearchHit(
        path="/agent.md",
        url="https://docs.example.com/agent",
        title="Agent",
        revision="r",
        chunk_id="c",
        content="",
        score=0.8,
        rank=1,
    )
    overhead = encoded_size(SearchResult(results=(hit,), partial=True, truncated=True))
    content = "x" * (24000 - overhead - 5)
    row = {
        "id": "c",
        "file_version": 1,
        "score": 0.8,
        "breadcrumb": "Agent",
        "content": content,
        "page": {"filesystem_version": 1, "path": hit.path, "url": hit.url, "title": hit.title, "revision": "r"},
    }
    monkeypatch.setattr(
        PageCoordinator, "_search_queries", lambda *args, **kwargs: [[row], RuntimeError("alternative failed")]
    )
    result = knowledge.search_pages("primary", alternatives=["alternative"])
    assert result.partial and result.warnings == ("alternative_unavailable",)
    assert result.truncated and result.omitted_count == 1 and not result.results
    assert encoded_size(result) <= 24000


@pytest.mark.asyncio
@pytest.mark.parametrize("async_search", [False, True])
@pytest.mark.parametrize("partial", [False, True])
async def test_public_search_output_allowance_preserves_ranked_prefix_and_exact_bytes(
    corpus, monkeypatch, async_search, partial
):
    from agno.knowledge.page import SearchHit, SearchResult, encoded_size
    from agno.knowledge.page._coordinator import PageCoordinator

    knowledge, _, _ = corpus
    hits = tuple(
        SearchHit(
            path=f"/page-{index}.md",
            url=f"https://docs.example.com/page-{index}",
            title=f"Page {index}",
            revision="r",
            chunk_id=str(index),
            content='é😀\\"\n' * 200,
            score=0.8,
            rank=index + 1,
        )
        for index in range(10)
    )
    rows = [
        {
            "id": hit.chunk_id,
            "file_version": 1,
            "score": hit.score,
            "breadcrumb": hit.title,
            "content": hit.content,
            "page": {
                "filesystem_version": 1,
                "path": hit.path,
                "url": hit.url,
                "title": hit.title,
                "revision": hit.revision,
            },
        }
        for hit in hits
    ]
    outcomes = [rows, RuntimeError("alternative failed")] if partial else [rows]
    monkeypatch.setattr(PageCoordinator, "_search_queries", lambda *args, **kwargs: outcomes)
    warnings = ("alternative_unavailable",) if partial else ()
    complete = SearchResult(results=hits, partial=partial, warnings=warnings)
    full_size = encoded_size(complete)
    assert 24_000 < full_size < 32_000

    async def search(**kwargs):
        alternatives = ["optional"] if partial else None
        if async_search:
            return await knowledge.asearch_pages("primary", alternatives=alternatives, **kwargs)
        return knowledge.search_pages("primary", alternatives=alternatives, **kwargs)

    default = await search()
    assert default.truncated and encoded_size(default) <= 24_000
    for allowance in (24_000, 26_000, full_size - 1, full_size, 32_000):
        result = await search(max_output_bytes=allowance)
        assert encoded_size(result) <= allowance
        assert result.results == hits[: len(result.results)]
        assert result.omitted_count == len(hits) - len(result.results)
        assert result.partial == partial and result.warnings == warnings
        assert result.truncated == (allowance < full_size)
        if allowance >= full_size:
            assert result == complete
        elif allowance == full_size - 1:
            assert result.omitted_count == 1
        if allowance == 24_000:
            assert result == default
    # An opt-in on one search must not change subsequent callers' default budget.
    assert await search() == default


@pytest.mark.asyncio
@pytest.mark.parametrize("allowance", [23_999, 32_001, True, False, 32_000.0, "32000", None])
async def test_public_search_rejects_invalid_output_allowance_before_embedding(corpus, allowance):
    knowledge, embedder, _ = corpus
    with pytest.raises(ValueError, match="invalid_search_output_budget"):
        knowledge.search_pages("primary", max_output_bytes=allowance)
    with pytest.raises(ValueError, match="invalid_search_output_budget"):
        await knowledge.asearch_pages("primary", max_output_bytes=allowance)
    assert embedder.calls == []


def test_alternative_wait_deadline_preserves_primary_results(corpus):
    import threading
    import time

    from sqlalchemy import event

    from agno.utils.bounded import WorkBudget

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")

    def delay(conn, cursor, statement, parameters, context, executemany):
        if "embedding <=>" in statement and threading.current_thread().name.startswith("knowledge-query"):
            # Simulate a response arriving after the caller's remaining deadline.
            time.sleep(0.15)

    event.listen(knowledge._page_engine, "after_cursor_execute", delay)
    try:
        result = knowledge._pages().search("Agent", alternatives=["tools"], budget=WorkBudget(0.1))
    finally:
        event.remove(knowledge._page_engine, "after_cursor_execute", delay)
    assert result.results and result.partial
    assert result.warnings == ("alternative_unavailable",)
    assert knowledge._page_engine.pool.checkedout() == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("parallel", [True, False])
@pytest.mark.parametrize("alternative_count", [1, 3])
@pytest.mark.parametrize("embedding_delay", [0, 1.2])
async def test_public_async_search_returns_primary_before_optional_deadline(
    corpus, monkeypatch, parallel, alternative_count, embedding_delay
):
    import asyncio
    import time
    from threading import BoundedSemaphore

    from sqlalchemy import event

    import agno.knowledge.page._coordinator as pages

    knowledge, embedder, _ = corpus
    await knowledge.async_sync_pages(url="https://docs.example.com/llms.txt")
    primary = await knowledge.asearch_pages("Agent")
    assert primary.results and not primary.partial
    if parallel:
        warm_search_pool(knowledge, alternative_count + 1)

    embed = embedder.get_embedding

    def delayed_embedding(content, *, timeout):
        if content == "Agent":
            time.sleep(embedding_delay)
        return embed(content, timeout=timeout)

    monkeypatch.setattr(embedder, "get_embedding", delayed_embedding)
    admission = BoundedSemaphore(2 if parallel else 0)
    monkeypatch.setattr(pages, "_PARALLEL_SEARCHES", admission)
    coordinator = knowledge._pages()
    hybrid = coordinator._hybrid_sql
    calls, cancelled = [], []

    def sql():
        calls.append(None)
        return hybrid() if len(calls) == 1 else "SELECT pg_sleep(3)"

    def cleanup_delay(context):
        if getattr(context.original_exception, "sqlstate", None) == "57014":
            cancelled.append(context.statement)
            # Leave real time for an ordinary rollback/connection cleanup after
            # PostgreSQL cancels optional SQL, not just for catching its exception.
            time.sleep(0.075)

    monkeypatch.setattr(coordinator, "_hybrid_sql", sql)
    monkeypatch.setattr(knowledge, "_pages", lambda: coordinator)
    event.listen(knowledge._page_engine, "handle_error", cleanup_delay)
    started = time.monotonic()
    try:
        result = await knowledge.asearch_pages(
            "Agent", alternatives=[f"optional {i}" for i in range(alternative_count)]
        )
        elapsed = time.monotonic() - started
        print(
            f"PUBLIC_ASYNC_DEADLINE parallel={parallel} alternatives={alternative_count} "
            f"embedding_delay={embedding_delay} seconds={elapsed:.6f}"
        )
        assert elapsed < 2
        assert result.results == primary.results
        assert result.partial and result.warnings == ("alternative_unavailable",)
        assert cancelled and set(cancelled) == {"SELECT pg_sleep(3)"}
        assert knowledge._page_engine.pool.checkedout() == 0
        assert len(calls) == alternative_count + 1
        if parallel:
            assert admission.acquire(blocking=False)
            assert admission.acquire(blocking=False)
            admission.release()
            admission.release()
        # Capacity is returned only after the parent and children have finished.
        acquired = 0
        try:
            while pages.READ_WORKERS._capacity.acquire(blocking=False):
                acquired += 1
            assert acquired == 8
        finally:
            for _ in range(acquired):
                pages.READ_WORKERS._capacity.release()
    finally:
        # Also drain the failed pre-fix worker before removing its listener.
        for _ in range(100):
            if knowledge._page_engine.pool.checkedout() == 0:
                break
            await asyncio.sleep(0.01)
        event.remove(knowledge._page_engine, "handle_error", cleanup_delay)


def test_public_contention_preserves_completed_primary_and_cleans_up(corpus, monkeypatch):
    import asyncio
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import event

    import agno.knowledge.page._coordinator as module

    knowledge, embedder, site = corpus
    url = "https://docs.example.com/llms.txt"
    knowledge.sync_pages(url=url)
    published = knowledge.read_page("/agent")
    sync_started, sync_release = threading.Event(), threading.Event()
    site["https://docs.example.com/agent.md"] += "\nNew publication after the search.\n"

    def fetch(self, address, max_bytes):
        if address.endswith("/agent.md"):
            sync_started.set()
            assert sync_release.wait(10)
        return site[address]

    monkeypatch.setattr(PageSource, "fetch", fetch)
    sync_results = []
    sync_thread = threading.Thread(target=lambda: sync_results.append(knowledge.sync_pages(url=url)))
    sync_thread.start()
    assert sync_started.wait(5)
    embedding_started, embedding_release, readers_ready = threading.Event(), threading.Event(), threading.Event()
    original = embedder.get_embedding

    def embed(content, *, timeout=30):
        if content == "question":
            embedding_started.set()
            assert embedding_release.wait(timeout)
        return original(content, timeout=timeout)

    monkeypatch.setattr(embedder, "get_embedding", embed)
    count = [0]
    lock = threading.Lock()
    read_times = []
    primary_times = []

    def before(conn, cursor, statement, params, context, many):
        if " AS total_chars" in statement:
            with lock:
                count[0] += 1
                if count[0] == 6:
                    readers_ready.set()
            # Simulate a 1.4-second database read on each real public aread_page
            # connection, after its existing transaction deadline is installed.
            cursor.execute("SELECT pg_sleep(1.4)")

    def after(conn, cursor, statement, params, context, many):
        if "WITH by_vector AS" in statement:
            primary_times.append(time.monotonic())

    event.listen(knowledge._page_engine, "before_cursor_execute", before)
    event.listen(knowledge._page_engine, "after_cursor_execute", after)

    def search():
        start = time.monotonic()
        try:
            result = asyncio.run(knowledge.asearch_pages("question", alternatives=["tools"]))
            return start, time.monotonic() - start, result
        except Exception:
            raise

    def read():
        start = time.monotonic()
        result = asyncio.run(knowledge.aread_page("/agent"))
        read_times.append(time.monotonic() - start)
        return result

    try:
        with ThreadPoolExecutor(max_workers=7) as pool:
            searched = pool.submit(search)
            assert embedding_started.wait(5)
            time.sleep(0.9)
            reads = [pool.submit(read) for _ in range(6)]
            assert readers_ready.wait(5)
            embedding_release.set()
            start, elapsed, outcome = searched.result(timeout=5)
            held = module.READ_WORKERS._capacity._value
            for r in reads:
                assert r.result(timeout=5).text
        time.sleep(0.1)
        print(
            "PUBLIC_CONTENTION",
            {
                "search_seconds": elapsed,
                "outcome": type(outcome).__name__,
                "primary_seconds": [t - start for t in primary_times],
                "read_seconds": read_times,
                "free_slots_at_timeout": held,
                "free_slots_after_cleanup": module.READ_WORKERS._capacity._value,
            },
            flush=True,
        )
        assert elapsed < 2 and primary_times and primary_times[0] - start < 1.5
        assert outcome.results and all(hit.revision == published.revision for hit in outcome.results)
        assert not outcome.partial and outcome.warnings == ()
        assert len(primary_times) == 2
        assert module.READ_WORKERS._capacity._value == 8
        assert knowledge._page_engine.pool.checkedout() == 1
        assert all(t < 2 for t in read_times)
    finally:
        embedding_release.set()
        sync_release.set()
        sync_thread.join(10)
        event.remove(knowledge._page_engine, "before_cursor_execute", before)
        event.remove(knowledge._page_engine, "after_cursor_execute", after)
    assert sync_results[0].updated == 1
    assert knowledge.read_page("/agent").revision != published.revision


def test_initialized_setup_during_sync_uses_validated_read_only_path(corpus, monkeypatch):
    import threading
    import time

    from sqlalchemy import event

    first, _, site = corpus
    url = "https://docs.example.com/llms.txt"
    first.sync_pages(url=url)
    entered, release = threading.Event(), threading.Event()

    def fetch(self, address, max_bytes):
        if address.endswith("/agent.md"):
            entered.set()
            assert release.wait(45)
        return site[address]

    monkeypatch.setattr(PageSource, "fetch", fetch)
    outcome = []

    def synchronize():
        try:
            outcome.append(first.sync_pages(url=url))
        except BaseException as e:
            outcome.append(e)

    worker = threading.Thread(target=synchronize)
    worker.start()
    assert entered.wait(5)
    second = Knowledge(
        contents_db=first.contents_db,
        vector_db=first.vector_db,
        page_store=FileSystem(first.contents_db, namespace=first.page_store.namespace),
    )
    statements = []
    from agno.db.postgres._bounded import bounded_engine

    second._page_engine = bounded_engine(second.contents_db.db_engine, capacity=8)

    def capture(conn, cursor, statement, parameters, context, many):
        statements.append(statement)

    event.listen(second._page_engine, "before_cursor_execute", capture)
    started = time.monotonic()
    try:
        second.setup()
        elapsed = time.monotonic() - started
        print("INITIALIZED_SETUP_DURING_SYNC", elapsed, flush=True)
        assert elapsed < 2 and second._page_ready
        assert not any("pg_advisory" in sql or sql.startswith(("ALTER", "CREATE", "INSERT")) for sql in statements)
        assert second.read_page("/agent").text == first.read_page("/agent").text
    finally:
        release.set()
        worker.join(10)
        if hasattr(second, "_page_engine"):
            second._page_engine.dispose()
    assert len(outcome) == 1 and not isinstance(outcome[0], BaseException)


def test_failed_initial_source_does_not_bind_namespace(corpus):
    from agno.knowledge.page import SyncFailed

    knowledge, embedder, site = corpus
    with pytest.raises(SyncFailed):
        knowledge.sync_pages(url="https://docs.example.com/typo.txt")
    embedder.fail = True
    assert knowledge.sync_pages(url="https://docs.example.com/llms.txt").status == "partial"
    embedder.fail = False
    site["https://docs.example.com/corrected.txt"] = site["https://docs.example.com/llms.txt"]
    assert knowledge.sync_pages(url="https://docs.example.com/corrected.txt").updated == 1
    with pytest.raises(ValueError, match="bound to another"):
        knowledge.sync_pages(url="https://docs.example.com/llms.txt")


@pytest.mark.parametrize("namespace", ["docs space", "docs%20encoded"])
def test_namespace_literal_and_hnsw_build_options(engine, namespace):
    from agno.vectordb.pgvector.index import HNSW

    db = PostgresDb(db_engine=engine)
    vector = PgVector(
        db=db,
        table_name="custom_" + uuid4().hex[:8],
        embedder=RecordingEmbedder(),
        vector_index=HNSW(m=24, ef_construction=123),
    )
    knowledge = Knowledge(content_db=db, page_store=FileSystem(db=db, namespace=namespace), vector_db=vector)
    knowledge.setup()
    knowledge.setup()
    coordinator = knowledge._pages()
    index_name = list(coordinator._search_indexes())[1][1]
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT pg_get_expr(i.indpred, i.indrelid), c.reloptions FROM pg_class c JOIN pg_index i ON i.indexrelid=c.oid WHERE c.relname=:name"
            ),
            {"name": index_name},
        ).one()
    assert knowledge.page_store.namespace in row[0]
    assert "%%" not in row[0]
    assert set(row[1]) == {"m=24", "ef_construction=123"}
    vector.vector_index = HNSW(m=16, ef_construction=200)
    with pytest.raises(ValueError, match="rebuild"):
        knowledge.setup()


def test_six_namespaces_concurrently_initialize_fresh_table(engine, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    barrier = Barrier(6)

    def fetch(self, url, maximum):
        return f"- [Page]({self.base}/page.md)" if url.endswith("llms.txt") else "# " + url

    monkeypatch.setattr(PageSource, "fetch", fetch)
    table = "setup_" + uuid4().hex[:8]

    def initialize(index):
        db = PostgresDb(db_engine=engine)
        knowledge = Knowledge(
            content_db=db,
            page_store=FileSystem(db=db, namespace=f"concurrent-{table}-{index}"),
            vector_db=PgVector(db=db, table_name=table, embedder=RecordingEmbedder()),
        )
        barrier.wait(timeout=5)
        knowledge.setup()
        knowledge.sync_pages(url=f"https://docs.example.com/n{index}/llms.txt")
        return knowledge

    with ThreadPoolExecutor(max_workers=6) as pool:
        initialized = list(pool.map(initialize, range(6)))
    assert len(initialized) == 6
    for index, knowledge in enumerate(initialized):
        knowledge.setup()
        pages = knowledge.list_pages().pages
        assert len(pages) == 1 and pages[0].namespace == knowledge.page_store.namespace
        assert knowledge.read_page("/page").text == f"# https://docs.example.com/n{index}/page.md"


@pytest.mark.parametrize("held", [7, 8])
@pytest.mark.parametrize("async_mode", [False, True])
def test_pool_checkout_budget_and_serial_fallback(corpus, held, async_mode):
    import asyncio
    import time

    from agno.knowledge.page import SearchUnavailable

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    warm_search_pool(knowledge, 8)
    with ExitStack() as stack:
        for _ in range(held):
            stack.enter_context(knowledge._page_engine.connect())
        start = time.monotonic()
        if held == 8:
            with pytest.raises(SearchUnavailable):
                if async_mode:
                    asyncio.run(knowledge.asearch_pages("Agent", alternatives=["tools"]))
                else:
                    knowledge.search_pages("Agent", alternatives=["tools"])
        else:
            result = (
                asyncio.run(knowledge.asearch_pages("Agent", alternatives=["tools"]))
                if async_mode
                else knowledge.search_pages("Agent", alternatives=["tools"])
            )
            assert result.results and not result.partial
        elapsed = time.monotonic() - start
        print("CHECKOUT", {"held": held, "async": async_mode, "seconds": elapsed})
        assert elapsed < 2.35
    deadline = time.monotonic() + 1
    while knowledge._page_engine.pool.checkedout() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert knowledge._page_engine.pool.checkedout() == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("batch", [False, True])
async def test_upsert_embeds_missing_documents_once_before_replacement(engine, async_mode, batch):
    from agno.exceptions import EmbeddingError
    from agno.knowledge.document import Document

    class Counter(RecordingEmbedder):
        def get_embedding_and_usage(self, text):
            return self.get_embedding(text), {"text": text}

        async def async_get_embedding_and_usage(self, text):
            return self.get_embedding_and_usage(text)

        async def async_get_embeddings_batch_and_usage(self, texts):
            pairs = [self.get_embedding_and_usage(value) for value in texts]
            return [p[0] for p in pairs], [p[1] for p in pairs]

    embedder = Counter()
    embedder.enable_batch = batch
    vector = PgVector(db=PostgresDb(db_engine=engine), table_name="upsert_" + uuid4().hex[:8], embedder=embedder)
    vector.create()
    documents = [
        Document(content="prepared", embedding=[0.2, 0.5, 1], usage={"prepared": True}),
        Document(content="missing"),
        Document(content="empty", embedding=[]),
    ]
    if async_mode:
        await vector.async_upsert("generation", documents)
    else:
        vector.upsert("generation", documents)
    assert embedder.calls == ["missing", "empty"]
    with engine.connect() as conn:
        rows = {row.content: row for row in conn.execute(vector.table.select())}
    assert len(rows) == 3
    assert list(rows["prepared"].embedding) == pytest.approx([0.2, 0.5, 1])
    assert rows["missing"].usage == {"text": "missing"}
    assert rows["empty"].usage == {"text": "empty"}
    embedder.fail = True
    with pytest.raises((EmbeddingError, RuntimeError)):
        if async_mode:
            await vector.async_upsert("generation", [Document(content="replacement")])
        else:
            vector.upsert("generation", [Document(content="replacement")])
    with engine.connect() as conn:
        assert len(conn.execute(vector.table.select()).all()) == 3


def test_concurrent_first_sync_failure_allows_corrected_source(corpus, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from agno.knowledge.page import SyncFailed

    knowledge, _, site = corpus
    entered, release = Event(), Event()

    def fetch(self, url, maximum):
        if url.endswith("typo.txt"):
            entered.set()
            assert release.wait(5)
            raise RuntimeError("unpublished source typo")
        return site[url]

    monkeypatch.setattr(PageSource, "fetch", fetch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(knowledge.sync_pages, url="https://docs.example.com/typo.txt")
        assert entered.wait(5)
        second = pool.submit(knowledge.sync_pages, url="https://docs.example.com/llms.txt")
        release.set()
        with pytest.raises(SyncFailed):
            first.result(timeout=5)
        assert second.result(timeout=5).updated == 1
    assert knowledge.read_page("/agent").text == site["https://docs.example.com/agent.md"]


def test_recycled_primary_connection_and_optional_fallback(corpus):
    from sqlalchemy import event

    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    engine = knowledge._page_engine
    established = []

    def record_connect(connection, record):
        established.append(1)

    def age_connection(connection, record):
        # Exercise SQLAlchemy's actual recycle branch on the next checkout.
        record.starttime = 0

    event.listen(engine, "connect", record_connect)
    event.listen(engine, "checkin", age_connection)
    try:
        for _ in range(3):
            result = knowledge.search_pages("Agent", alternatives=["tools"])
            assert result.results and not result.partial
        assert len(established) >= 2
        assert engine.pool.checkedout() == 0
    finally:
        event.remove(engine, "connect", record_connect)
        event.remove(engine, "checkin", age_connection)


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("replacement", [False, True])
async def test_generic_upsert_preserves_partial_embeddings_without_reembedding(engine, async_mode, batch, replacement):
    from agno.knowledge.document import Document

    class PartialEmbedder(RecordingEmbedder):
        def get_embedding_and_usage(self, text):
            self.calls.append(text)
            if self.fail:
                raise RuntimeError("provider failed")
            return ([] if text == "unusable" else [1.0, 0.5, 0.2]), {"text": text}

        async def async_get_embedding_and_usage(self, text):
            return self.get_embedding_and_usage(text)

        async def async_get_embeddings_batch_and_usage(self, texts):
            pairs = [self.get_embedding_and_usage(value) for value in texts]
            return [pair[0] for pair in pairs], [pair[1] for pair in pairs]

    embedder = PartialEmbedder()
    embedder.enable_batch = batch
    vector = PgVector(db=PostgresDb(db_engine=engine), table_name="partial_" + uuid4().hex[:8], embedder=embedder)
    vector.create()
    if replacement:
        vector.upsert("generation", [Document(content="old")])
    embedder.calls.clear()
    documents = [Document(content="usable"), Document(content="unusable")]
    if async_mode:
        await vector.async_upsert("generation", documents)
    else:
        vector.upsert("generation", documents)
    assert embedder.calls == ["usable", "unusable"]
    assert documents[1].embedding == []  # Ingestion can still account for the shortfall.
    with engine.connect() as conn:
        rows = conn.execute(vector.table.select()).all()
    assert [row.content for row in rows] == ["usable"]
    assert rows[0].usage == {"text": "usable"}
    embedder.fail = True
    with pytest.raises(RuntimeError, match="provider failed"):
        if async_mode:
            await vector.async_upsert("generation", [Document(content="replacement")])
        else:
            vector.upsert("generation", [Document(content="replacement")])
    with engine.connect() as conn:
        assert [row.content for row in conn.execute(vector.table.select())] == ["usable"]


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_generic_knowledge_tracks_partial_embedding_ingestion(engine, async_mode):
    from agno.knowledge.document import Document
    from agno.knowledge.reader.base import Reader

    class PartialEmbedder(RecordingEmbedder):
        def get_embedding_and_usage(self, text):
            self.calls.append(text)
            return ([] if text == "unusable" else [1.0, 0.5, 0.2]), None

        async def async_get_embedding_and_usage(self, text):
            return self.get_embedding_and_usage(text)

    class SplitReader(Reader):
        def read(self, *args, **kwargs):
            return [Document(content="usable"), Document(content="unusable")]

        async def async_read(self, *args, **kwargs):
            return self.read()

    name = "partial_knowledge_" + uuid4().hex[:8]
    embedder = PartialEmbedder()
    db = PostgresDb(db_engine=engine)
    vector = PgVector(db=db, table_name=name, embedder=embedder)
    vector.create()
    knowledge = Knowledge(content_db=db, vector_db=vector)
    if async_mode:
        await knowledge.ainsert(name=name, text_content="source document", reader=SplitReader())
    else:
        knowledge.insert(name=name, text_content="source document", reader=SplitReader())
    contents, _ = knowledge.get_content()
    content = next(item for item in contents if item.name == name)
    assert content.status.value == "partial"
    assert "1 of 2 chunks" in content.status_message
    assert embedder.calls == ["usable", "unusable"]
    with engine.connect() as conn:
        assert [row.content for row in conn.execute(vector.table.select())] == ["usable"]


def test_legacy_default_hnsw_index_requires_explicit_operator_rebuild(corpus):
    import re

    knowledge, _, _ = corpus
    assert knowledge.sync_pages(url="https://docs.example.com/llms.txt").updated == 1
    coordinator = knowledge._pages()
    schema, name, table, definition = list(coordinator._search_indexes())[1]
    legacy = re.sub(r" WITH \([^)]*\)", "", definition)
    with knowledge._page_engine.begin() as conn:
        conn.execute(text(f'DROP INDEX "{schema}"."{name}"'))
        conn.execute(text(f'CREATE INDEX "{name}" ON {table} {legacy}'))
    with pytest.raises(ValueError, match="rebuild .*ef_construction=200"):
        knowledge.setup()
    with knowledge._page_engine.connect() as conn:
        assert (
            conn.execute(text("SELECT reloptions FROM pg_class WHERE relname=:name"), {"name": name}).scalar() is None
        )
    assert knowledge.read_page("/agent").text.startswith("# Agent")


@pytest.mark.asyncio
async def test_page_filesystem_public_reads_are_lazy_scoped_and_async_equivalent(corpus, monkeypatch):
    from agno.knowledge.page import PageFileSystem

    knowledge, _, site = corpus
    site["https://docs.example.com/llms.txt"] += "\n- [Scoped](https://docs.example.com/scope/a.md)"
    site["https://docs.example.com/scope/a.md"] = "# Scoped\n\nneedle\n"
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    listing, reading, grepping = knowledge.list_pages, knowledge.read_page, knowledge.grep_pages
    calls = []

    def list_pages(**kwargs):
        calls.append(("list", kwargs))
        return listing(**kwargs)

    def read_page(path, **kwargs):
        calls.append(("read", path))
        return reading(path, **kwargs)

    def grep_pages(*args, **kwargs):
        calls.append(("grep", kwargs))
        return grepping(*args, **kwargs)

    monkeypatch.setattr(knowledge, "list_pages", list_pages)
    monkeypatch.setattr(knowledge, "read_page", read_page)
    monkeypatch.setattr(knowledge, "grep_pages", grep_pages)
    files = PageFileSystem(knowledge=knowledge)
    sync = files.run_command("cat /agent")
    assert "Use Agent with tools" in sync
    assert calls == [("list", {"limit": 1}), ("read", "/agent.md")]
    calls.clear()
    assert await files.arun_command("cat /agent") == sync
    assert calls == [("list", {"limit": 1}), ("read", "/agent.md")]
    calls.clear()
    assert files.run_command("ls /scope") == "a.md"
    lists = [kwargs for kind, kwargs in calls if kind == "list"]
    assert lists == [
        {"limit": 1},
        {"prefix": "/scope/", "cursor": None, "limit": 200},
        {"prefix": "/scope.md", "limit": 1},
    ]
    assert not any(kind == "read" for kind, _ in calls)
    calls.clear()
    assert files.run_command("rg -l needle /") == "[1 matching lines in 1 files]\n/scope/a.md"
    assert calls == [("list", {"limit": 1}), ("grep", {"prefix": "/", "ignore_case": False, "limit": 100})]


def test_page_filesystem_real_publication_invalidates_cached_and_continued_reads(corpus, monkeypatch):
    from agno.knowledge.page import PageFileSystem

    knowledge, _, site = corpus
    url = "https://docs.example.com/agent.md"
    site[url] = "# Old\n" + "old text\n" * 4000
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    files = PageFileSystem(knowledge=knowledge)
    assert "old text" in files.get_corpus()["/agent.md"]
    old_snapshot = files.get_corpus()
    site[url] = "# New\n\nNew body\n"
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    with pytest.raises(PageChanged):
        old_snapshot["/agent.md"]
    assert "New body" in files.run_command("cat /agent")
    site[url] = "# Long\n" + "old text\n" * 4000
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    original = knowledge.read_page

    def refresh_after_first_read(path, **kwargs):
        result = original(path, **kwargs)
        if result.next_offset is not None and kwargs.get("offset", 0) == 0:
            site[url] = "# Refreshed\n\nNew body\n"
            knowledge.sync_pages(url="https://docs.example.com/llms.txt")
        return result

    monkeypatch.setattr(knowledge, "read_page", refresh_after_first_read)
    with pytest.raises(PageChanged):
        files.run_command("cat /agent")
    assert "New body" in files.run_command("cat /agent")


@pytest.mark.asyncio
@pytest.mark.parametrize("async_command", [False, True])
@pytest.mark.parametrize(
    "command",
    ["ls /Getting%20Started", "ls /Getting%20Started.md", "tree /Getting%20Started", "tree /Getting%20Started.md"],
)
async def test_page_filesystem_encoded_file_listing_uses_canonical_metadata(
    corpus, monkeypatch, command, async_command
):
    from agno.knowledge.page import PageFileSystem

    knowledge, _, site = corpus
    site["https://docs.example.com/llms.txt"] = "- [Getting Started](https://docs.example.com/Getting%20Started.md)"
    site["https://docs.example.com/Getting%20Started.md"] = "# Getting Started\n\nPublished body.\n"
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    assert knowledge.list_pages().pages[0].path == "/Getting Started.md"

    def no_body_reads(*args, **kwargs):
        pytest.fail("file listing must use metadata only")

    monkeypatch.setattr(knowledge, "read_page", no_body_reads)
    files = PageFileSystem(knowledge=knowledge)
    output = await files.arun_command(command) if async_command else files.run_command(command)
    assert output == "/Getting%20Started.md"


def _publish_filesystem_pages(corpus, documents):
    knowledge, _, site = corpus
    site["https://docs.example.com/llms.txt"] = "\n".join(
        f"- [Page](https://docs.example.com{path})" for path in documents
    )
    site.update(("https://docs.example.com" + path, body) for path, body in documents.items())
    assert knowledge.sync_pages(url="https://docs.example.com/llms.txt").status == "completed"
    return knowledge


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("target", ["/concepts/agent", "/concepts/agent.md"])
async def test_page_filesystem_exact_search_cannot_be_starved_by_sibling(corpus, monkeypatch, async_mode, target):
    from agno.knowledge.page import PageFileSystem

    knowledge = _publish_filesystem_pages(
        corpus,
        {
            "/concepts/agent-intro.md": "needle sibling\n" * 110,
            "/concepts/agent.md": "needle requested\n",
            "/concepts/agent/child.md": "needle child\n",
        },
    )
    original = knowledge.list_pages

    def scoped_listing(**kwargs):
        assert kwargs == {"limit": 1} or kwargs["prefix"].startswith("/concepts/agent")
        return original(**kwargs)

    monkeypatch.setattr(knowledge, "list_pages", scoped_listing)
    files = PageFileSystem(knowledge=knowledge)
    command = "rg needle " + target
    result = await files.arun_command(command) if async_mode else files.run_command(command)
    assert "/concepts/agent.md:1:needle requested" in result
    assert "sibling" not in result
    assert ("needle child" in result) == (not target.endswith(".md"))


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["lazy", "eager", "async"])
async def test_page_filesystem_canonical_paths_and_scope_cover_all_access(corpus, mode):
    from agno.knowledge.page import PageFileSystem
    from agno.knowledge.page._commands import run_command

    knowledge = _publish_filesystem_pages(
        corpus,
        {
            "/Getting%20Started/a%20b.md": "needle requested\n",
            "/Getting%20Started/index.md": "needle index\n",
            "/Getting%20Started-sibling.md": "needle sibling\n",
            "/outside.md": "needle outside\n",
        },
    )
    files = PageFileSystem(knowledge=knowledge)
    prefix = "/Getting%20Started/"
    mapping = (
        await files.aget_corpus(prefix=prefix)
        if mode == "async"
        else files.get_corpus(lazy=mode == "lazy", prefix=prefix)
    )
    assert mapping["/Getting%20Started/a%20b.md"] == "needle requested\n"
    assert "/Getting%20Started/a%20b.md" in mapping
    assert "/outside.md" not in mapping and mapping.get("/outside.md") is None
    assert set(mapping) == {"/Getting Started/a b.md", "/Getting Started/index.md"}
    for command in ("ls", "find", "tree", "rg needle", 'rg "needl[e]"'):
        result = run_command(command + " /Getting%20Started", mapping)
        assert "a b.md" in result
        assert "outside" not in result and "sibling" not in result
    for command in ("cat", "head", "tail", "wc", "rg needle", 'rg "needl[e]"'):
        result = run_command(command + " /Getting%20Started/a%20b", mapping)
        assert "a b.md" in result and "no such" not in result
    assert "needle index" in run_command("cat /Getting%20Started", mapping)
    assert "needle outside" not in run_command("cat /outside /Getting%20Started/a%20b", mapping)
    for command in ("rg needle /", 'rg "needl[e]" /'):
        result = run_command(command, mapping)
        assert "needle requested" in result and "outside" not in result and "sibling" not in result
    # A bare prefix keeps public page API prefix semantics, including sibling names.
    assert "/Getting Started-sibling.md" in files.get_corpus(prefix="/Getting%20Started")


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("command", ["cat", "head", "tail", "wc"])
async def test_page_filesystem_invalid_targets_do_not_abort_later_reads(corpus, async_mode, command):
    from agno.knowledge.page import PageFileSystem

    knowledge = _publish_filesystem_pages(corpus, {"/valid.md": "needle requested\n"})
    files = PageFileSystem(knowledge=knowledge)
    query = command + " /scope/../valid /scope/./valid /valid#heading /valid?query /valid"
    result = await files.arun_command(query) if async_mode else files.run_command(query)
    assert result.count("invalid page path") == 4
    assert "/valid.md" in result
    if command != "wc":
        assert "needle requested" in result


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("direct", [False, True])
async def test_page_filesystem_unpublished_selected_page_retains_typed_error(corpus, monkeypatch, async_mode, direct):
    from agno.knowledge.page import PageFileSystem, PageNotFound

    documents = {"/scope/a.md": "needle\n" * 4000, "/scope/b.md": "needle\n"}
    knowledge = _publish_filesystem_pages(corpus, documents)
    original = knowledge.read_page
    refreshed = False

    def unpublish(path, **kwargs):
        nonlocal refreshed
        if path == "/scope/a.md" and not refreshed and (not direct or kwargs.get("offset", 0) > 0):
            refreshed = True
            _publish_filesystem_pages(corpus, {"/scope/b.md": documents["/scope/b.md"]})
        return original(path, **kwargs)

    monkeypatch.setattr(knowledge, "read_page", unpublish)
    files = PageFileSystem(knowledge=knowledge)
    command = "cat /scope/a" if direct else 'rg "needl[e]" /scope'
    with pytest.raises(PageNotFound):
        if async_mode:
            await files.arun_command(command)
        else:
            files.run_command(command)


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_page_filesystem_tool_reads_published_pages_and_preserves_revision_errors(
    corpus, monkeypatch, async_mode
):
    import json

    from agno.knowledge.page import PageFileSystem
    from agno.tools.function import FunctionCall

    knowledge, _, _ = corpus
    assert knowledge.sync_pages(url="https://docs.example.com/llms.txt").updated == 1
    files = PageFileSystem(knowledge=knowledge)
    toolkit = files.tools(tool_name="query_docs_filesystem", description="Read published docs.")
    functions = toolkit.get_async_functions() if async_mode else toolkit.get_functions()
    function = functions["query_docs_filesystem"]
    function.process_entrypoint()
    call = FunctionCall(function=function, arguments={"command": "cat /agent"})
    result = await call.aexecute() if async_mode else call.execute()
    assert result.status == "success" and "# Agent" in result.result

    def changed(*args, **kwargs):
        raise PageChanged(current_revision="new-publication")

    monkeypatch.setattr(knowledge, "read_page", changed)
    call = FunctionCall(function=function, arguments={"command": "cat /agent"})
    result = await call.aexecute() if async_mode else call.execute()
    assert result.status == "success"
    assert json.loads(result.result) == {
        "schema_version": 1,
        "error": "page_changed",
        "current_revision": "new-publication",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_page_filesystem_section_search_and_explicit_files_bound_database_access(corpus, monkeypatch, async_mode):
    from agno.knowledge.page import PageFileSystem

    documents = {f"/agents/child-{i:03}.md": "ordinary child\n" for i in range(250)}
    documents.update(
        {
            "/agents.md": "needle overview\n",
            "/agents/child-249.md": "needle child\n",
            "/agents-other.md": "needle sibling\n" * 110,
            "/index.md": "root index\n",
        }
    )
    knowledge = _publish_filesystem_pages(corpus, documents)
    original_list, original_read, original_grep = knowledge.list_pages, knowledge.read_page, knowledge.grep_pages
    calls = []

    def listing(**kwargs):
        # Directory existence and exact-file metadata may each need one record;
        # no command here should enumerate any of the 250 children.
        assert kwargs.get("limit") == 1
        calls.append(("list", kwargs.get("prefix")))
        return original_list(**kwargs)

    def read(path, **kwargs):
        assert path in ("/agents.md", "/index.md")
        calls.append(("read", path))
        return original_read(path, **kwargs)

    def grep(query, **kwargs):
        assert kwargs["prefix"] == "/agents/" and kwargs["limit"] == 100
        calls.append(("grep", query))
        return original_grep(query, **kwargs)

    monkeypatch.setattr(knowledge, "list_pages", listing)
    monkeypatch.setattr(knowledge, "read_page", read)
    monkeypatch.setattr(knowledge, "grep_pages", grep)

    for command, expected in (
        ("rg absent /agents", "rg: no matches for 'absent'"),
        (
            "rg needle /agents",
            "[2 matching lines in 2 files]\n/agents.md:1:needle overview\n/agents/child-249.md:1:needle child",
        ),
        ("ls /agents.md", "/agents.md"),
        ("rg absent /agents.md", "rg: no matches for 'absent'"),
        ("cat / /agents.md", "==> /index.md <==\nroot index\n\n\n==> /agents.md <==\nneedle overview\n"),
    ):
        calls.clear()
        files = PageFileSystem(knowledge=knowledge)
        result = await files.arun_command(command) if async_mode else files.run_command(command)
        assert result == expected
        assert sum(kind == "grep" for kind, _ in calls) == int(command.endswith(" /agents"))
        if command.endswith(".md") and not command.startswith("cat"):
            assert ("list", "/agents/") not in calls


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_full_page_read_bounds_unicode_and_preserves_publication_errors(corpus, async_mode):
    from sqlalchemy import event

    from agno.knowledge.page import PageNotFound

    knowledge, _, site = corpus
    site["https://docs.example.com/agent.md"] = "# Agent\n\n" + ('你好😀\\"\n' * 5000)
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    page = knowledge.list_pages().pages[0]
    short = knowledge.read_page(page.path, revision=page.revision, max_chars=24000)
    assert short.next_offset is not None
    statements = []

    def capture(conn, cursor, statement, parameters, context, many):
        if " AS total_chars" in statement:
            statements.append((statement, parameters))

    async def read(**kwargs):
        if async_mode:
            return await knowledge.aread_full_page(page.path, **kwargs)
        return knowledge.read_full_page(page.path, **kwargs)

    event.listen(knowledge._page_engine, "before_cursor_execute", capture)
    try:
        body = await read(revision=page.revision, max_chars=short.total_chars)
        assert body == site["https://docs.example.com/agent.md"]
        assert len(statements) == 1 and "substr(" in statements[0][0]
        assert await read(revision=page.revision, max_chars=2**31 - 1) == body
        statements.clear()
        with pytest.raises(ValueError, match="max_chars"):
            await read(max_chars=2**31)
        assert not statements
        assert await read(revision=page.revision, max_chars=short.total_chars - 1) is None
        statements.clear()
        assert await read(max_chars=0) is None
        assert not statements
    finally:
        event.remove(knowledge._page_engine, "before_cursor_execute", capture)

    site["https://docs.example.com/agent.md"] = "# Agent\n\nNew publication.\n"
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    with pytest.raises(PageChanged):
        await read(revision=page.revision, max_chars=1)
    assert await read() == site["https://docs.example.com/agent.md"]
    if async_mode:
        with pytest.raises(PageNotFound):
            await knowledge.aread_full_page("/missing")
    else:
        with pytest.raises(PageNotFound):
            knowledge.read_full_page("/missing")


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_full_page_database_deadline_recovers_after_lock(corpus, async_mode):
    knowledge, _, site = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")

    async def read(timeout):
        if async_mode:
            return await knowledge.aread_full_page("/agent", timeout=timeout)
        return knowledge.read_full_page("/agent", timeout=timeout)

    with knowledge.page_store.backend.db_engine.begin() as conn:
        table = knowledge.page_store.backend.table
        quoted = conn.dialect.identifier_preparer.format_table(table)
        conn.execute(text(f"LOCK TABLE {quoted} IN ACCESS EXCLUSIVE MODE"))
        with pytest.raises(PageError):
            await read(0.05)
    assert await read(2) == site["https://docs.example.com/agent.md"]


@pytest.mark.parametrize("asynchronous", [False, True])
def test_source_relocation_dry_run_apply_retry_and_citation_refresh(corpus, asynchronous):
    import asyncio

    knowledge, embedder, site = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before_page = knowledge.list_pages().pages[0]
    before_text = knowledge.read_full_page(before_page.path)
    calls = list(embedder.calls)

    def inspect_source():
        return asyncio.run(knowledge.ainspect_page_source()) if asynchronous else knowledge.inspect_page_source()

    def migrate(**kwargs):
        args = dict(expected_source=old, target_source=new, **kwargs)
        return (
            asyncio.run(knowledge.amigrate_page_source(**args))
            if asynchronous
            else knowledge.migrate_page_source(**args)
        )

    before = inspect_source()
    plan = migrate()
    assert plan.dry_run and not plan.changed and plan.before == plan.after == before
    changed = migrate(dry_run=False)
    assert changed.changed and changed.after.source == new
    assert changed.after.revision == before.revision + 1
    assert not migrate(dry_run=False).changed
    assert inspect_source() == changed.after
    assert knowledge.list_pages().pages[0] == before_page
    assert knowledge.read_full_page(before_page.path) == before_text
    assert embedder.calls == calls
    with pytest.raises(ValueError, match="another documentation source"):
        knowledge.sync_pages(url=old)
    site[new] = "- [Agent](https://public.example.com/agent.md)"
    site["https://public.example.com/agent.md"] = site["https://docs.example.com/agent.md"]
    assert knowledge.sync_pages(url=new).updated == 1
    assert knowledge.list_pages().pages[0].url == "https://public.example.com/agent"
    assert knowledge.read_full_page(before_page.path) == before_text
    assert embedder.calls == calls


def test_source_relocation_rejects_wrong_source_path_storage_and_unbound_namespace(corpus):
    from sqlalchemy import update

    knowledge, _, _ = corpus
    args = dict(
        expected_source="https://docs.example.com/llms.txt", target_source="https://public.example.com/llms.txt"
    )
    with pytest.raises(ValueError, match="does not match"):
        knowledge.migrate_page_source(**args)
    knowledge.sync_pages(url=args["expected_source"])
    before = knowledge.inspect_page_source()
    for bad in (
        {**args, "expected_source": "https://wrong.example.com/llms.txt"},
        {**args, "target_source": "https://public.example.com/other.txt"},
        {**args, "target_source": "http://public.example.com/llms.txt"},
        {**args, "target_source": "https://user:secret@public.example.com/llms.txt"},
        {**args, "dry_run": "false"},
    ):
        with pytest.raises(ValueError):
            knowledge.migrate_page_source(**bad)
        assert knowledge.inspect_page_source() == before
    pages = knowledge._pages()
    with pages.engine.begin() as conn:
        conn.execute(
            update(pages.binding).where(pages.binding.c.namespace == pages.namespace).values(vectors="ai.wrong_vectors")
        )
    with pytest.raises(ValueError, match="another knowledge catalog or vector table"):
        knowledge.migrate_page_source(**args, dry_run=False)


def test_source_relocation_rejects_active_sync_and_rolls_back_failed_transaction(corpus):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from sqlalchemy import event

    from agno.knowledge.page import PageSourceBusy

    knowledge, _, _ = corpus
    args = dict(
        expected_source="https://docs.example.com/llms.txt",
        target_source="https://public.example.com/llms.txt",
        dry_run=False,
    )
    knowledge.sync_pages(url=args["expected_source"])
    before = knowledge.inspect_page_source()
    entered, release = Event(), Event()

    def hold_sync(discovered, published):
        entered.set()
        assert release.wait(5)

    with ThreadPoolExecutor(1) as pool:
        sync = pool.submit(knowledge.sync_pages, url=args["expected_source"], validate_discovery=hold_sync)
        assert entered.wait(5)
        try:
            with pytest.raises(PageSourceBusy):
                knowledge.migrate_page_source(**args)
        finally:
            release.set()
        sync.result()
    assert knowledge.inspect_page_source() == before
    pages = knowledge._pages()

    def fail_after_update(conn, cursor, statement, parameters, context, many):
        if statement.startswith("UPDATE ") and pages.binding.name in statement:
            raise RuntimeError("injected failure after update")

    event.listen(pages.engine, "after_cursor_execute", fail_after_update)
    try:
        with pytest.raises(RuntimeError, match="injected failure"):
            knowledge.migrate_page_source(**args)
    finally:
        event.remove(pages.engine, "after_cursor_execute", fail_after_update)
    assert knowledge.inspect_page_source() == before
    assert knowledge.migrate_page_source(**args).changed


def _hold(pages, hook, matches=None):
    """Block the first matching statement (or the first commit) on this engine until released.

    Returns (entered, release, remove). Callers release and remove in ``finally``.
    """
    from threading import Event

    from sqlalchemy import event

    entered, release, armed = Event(), Event(), [True]

    def pause():
        armed[0] = False
        entered.set()
        assert release.wait(15)

    def on_cursor(conn, cursor, statement, parameters, context, many):
        if armed[0] and matches(statement):
            pause()

    def on_commit(conn):
        if armed[0]:
            pause()

    listener = on_commit if hook == "commit" else on_cursor
    event.listen(pages.engine, hook, listener)
    return entered, release, lambda: event.remove(pages.engine, hook, listener)


def _hold_before_row_lock(pages):
    """A migration blocked here already owns the namespace advisory lock but not the row lock."""
    return _hold(pages, "before_cursor_execute", lambda s: "FOR UPDATE" in s and pages.binding.name in s)


def _hold_after_update(pages):
    """A migration blocked here has executed its UPDATE but not committed."""
    return _hold(pages, "after_cursor_execute", lambda s: s.startswith("UPDATE") and pages.binding.name in s)


def _three_pages(site, base):
    site[base + "/llms.txt"] = "\n".join(
        "- [" + n + "](" + base + "/" + n + ".md)" for n in ("agent", "team", "workflow")
    )
    site[base + "/agent.md"] = "# Agent\n\n" + "\n\n".join(
        "## Section " + str(i) + "\n\n" + ("Agent tools paragraph number " + str(i) + ". ") * 30 for i in range(8)
    )
    site[base + "/team.md"] = "# Team\n\nUse Team with members.\n"
    site[base + "/workflow.md"] = "# Workflow\n\nUse Workflow with steps.\n"


def _mirror(site, old_base, new_base):
    for url in list(site):
        if url.startswith(old_base + "/"):
            site[new_base + url[len(old_base) :]] = site[url].replace(old_base, new_base)


def _rows(engine, binding):
    """Every row of the catalog, filesystem, vector and binding tables, read with plain SQL.

    Uses the fixture's own engine and the table names the binding reports, so the
    oracle does not depend on the coordinator's readback helpers.
    """
    import json

    names = (binding.catalog, binding.filesystem, binding.vectors, binding.filesystem + "_knowledge")
    with engine.connect() as conn:
        return {
            name: sorted(
                json.dumps(dict(row), sort_keys=True, default=str)
                for row in conn.execute(text("SELECT * FROM " + name)).mappings()
            )
            for name in names
        }


def _advisory_locks(pages):
    with pages.engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' "
                "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
            )
        ).scalar_one()


def _sibling(knowledge, namespace):
    return Knowledge(
        contents_db=knowledge.contents_db,
        vector_db=knowledge.vector_db,
        page_store=FileSystem(knowledge.contents_db, namespace=namespace),
    )


def test_source_relocation_held_lock_rejects_competitors_and_leaves_other_namespaces_free(corpus):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    from agno.knowledge.page import PageSourceBusy

    knowledge, _, site = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    stale = "https://two.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before = knowledge.inspect_page_source()
    pages = knowledge._pages()
    site["https://other.example.com/llms.txt"] = "- [Agent](https://other.example.com/agent.md)"
    site["https://other.example.com/agent.md"] = site["https://docs.example.com/agent.md"]
    other = _sibling(knowledge, "other-" + pages.namespace)
    other.setup()
    other.sync_pages(url="https://other.example.com/llms.txt")
    entered, release, remove = _hold_before_row_lock(pages)
    try:
        with ThreadPoolExecutor(1) as pool:
            holder = pool.submit(knowledge.migrate_page_source, expected_source=old, target_source=new, dry_run=False)
            assert entered.wait(5)
            assert _advisory_locks(pages) == 1
            with pytest.raises(PageSourceBusy):
                knowledge.migrate_page_source(expected_source=old, target_source=stale, dry_run=False)
            with pytest.raises(PageSourceBusy):
                asyncio.run(knowledge.amigrate_page_source(expected_source=old, target_source=new, dry_run=False))
            with pytest.raises(PageSourceBusy):
                knowledge.migrate_page_source(expected_source=old, target_source=new)
            assert knowledge.inspect_page_source() == before
            assert asyncio.run(knowledge.ainspect_page_source()) == before
            assert knowledge.read_page("/agent.md").url == "https://docs.example.com/agent"
            # Another namespace's lock key differs, so its relocation proceeds during the hold.
            moved = other.migrate_page_source(
                expected_source="https://other.example.com/llms.txt",
                target_source="https://moved.example.com/llms.txt",
                dry_run=False,
            )
            assert moved.changed
            release.set()
            applied = holder.result(timeout=10)
    finally:
        release.set()
        remove()
        if hasattr(other, "_page_engine"):
            other._page_engine.dispose()
    assert applied.changed and applied.after.source == new and applied.after.revision == before.revision + 1
    assert _advisory_locks(pages) == 0
    # Sequential control: after the commit the stale competitor hits the source guard, not the lock.
    with pytest.raises(ValueError, match="does not match"):
        knowledge.migrate_page_source(expected_source=old, target_source=stale, dry_run=False)
    assert not asyncio.run(
        knowledge.amigrate_page_source(expected_source=old, target_source=new, dry_run=False)
    ).changed
    assert knowledge.inspect_page_source() == applied.after


def test_source_relocation_state_matrix(corpus):
    from sqlalchemy import delete, insert

    knowledge, _, _ = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    pages = knowledge._pages()

    unready = _sibling(knowledge, knowledge.page_store.namespace)
    with pytest.raises(ValueError, match="call Knowledge.setup"):
        unready.inspect_page_source()
    with pytest.raises(ValueError, match="call Knowledge.setup"):
        unready.migrate_page_source(expected_source=old, target_source=new, dry_run=False)

    # Initialized but never synced: the row exists with source NULL.
    before = knowledge.inspect_page_source()
    assert before.source is None and before.revision == 0
    with pytest.raises(ValueError, match="does not match"):
        knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    assert knowledge.inspect_page_source() == before

    with pages.engine.begin() as conn:
        conn.execute(delete(pages.binding).where(pages.binding.c.namespace == pages.namespace))
    with pytest.raises(ValueError, match="not initialized"):
        knowledge.inspect_page_source()
    with pytest.raises(ValueError, match="not initialized"):
        knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    with pages.engine.begin() as conn:
        conn.execute(
            insert(pages.binding).values(namespace=pages.namespace, catalog=before.catalog, vectors=before.vectors)
        )
    assert knowledge.inspect_page_source() == before

    knowledge.sync_pages(url=old)
    synced = knowledge.inspect_page_source()
    assert synced.source == old and synced.revision > 0
    same = knowledge.migrate_page_source(expected_source=old, target_source=old, dry_run=False)
    assert not same.changed and same.after == synced
    with pytest.raises(ValueError, match="does not match"):
        knowledge.migrate_page_source(expected_source=new, target_source=new, dry_run=False)
    assert knowledge.inspect_page_source() == synced

    applied = knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    assert applied.changed and applied.after.revision == synced.revision + 1
    # Once the binding equals the target, the request is a no-op whatever expected_source says.
    retry = knowledge.migrate_page_source(
        expected_source="https://wrong.example.com/llms.txt", target_source=new, dry_run=False
    )
    assert not retry.changed and retry.after == applied.after
    assert knowledge.inspect_page_source() == applied.after


def test_source_relocation_changes_only_the_binding_row(corpus, engine):
    import json

    knowledge, embedder, site = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    _three_pages(site, "https://docs.example.com")
    assert knowledge.sync_pages(url=old).updated == 3
    other = _sibling(knowledge, "sentinel-" + knowledge.page_store.namespace)
    fresh = None
    try:
        other.setup()
        _three_pages(site, "https://sentinel.example.com")
        assert other.sync_pages(url="https://sentinel.example.com/llms.txt").updated == 3
        binding = knowledge.inspect_page_source()
        base_rows = _rows(engine, binding)
        calls = list(embedder.calls)

        assert knowledge.inspect_page_source() == binding
        plan = knowledge.migrate_page_source(expected_source=old, target_source=new)
        assert plan.dry_run and not plan.changed and plan.before == plan.after == binding
        assert _rows(engine, binding) == base_rows

        applied = knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
        assert applied.changed
        after_rows = _rows(engine, binding)
        for name in (binding.catalog, binding.filesystem, binding.vectors):
            assert after_rows[name] == base_rows[name], name
        table = binding.filesystem + "_knowledge"
        changed = set(after_rows[table]) ^ set(base_rows[table])
        assert len(changed) == 2, changed
        old_row, new_row = sorted((json.loads(r) for r in changed), key=lambda r: r["revision"])
        assert old_row["namespace"] == new_row["namespace"] == binding.namespace
        assert (old_row["source"], new_row["source"]) == (old, new)
        assert new_row["revision"] == old_row["revision"] + 1
        assert {k: v for k, v in old_row.items() if k not in ("source", "revision")} == {
            k: v for k, v in new_row.items() if k not in ("source", "revision")
        }

        assert not knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False).changed
        assert _rows(engine, binding) == after_rows
        assert embedder.calls == calls
        fresh = _sibling(knowledge, knowledge.page_store.namespace)
        fresh.setup()
        assert fresh.inspect_page_source() == applied.after
        assert other.inspect_page_source().source == "https://sentinel.example.com/llms.txt"
    finally:
        for instance in (other, fresh):
            if instance is not None and hasattr(instance, "_page_engine"):
                instance._page_engine.dispose()


def test_source_relocation_refresh_sync_updates_every_citation_surface_without_document_embeddings(corpus, engine):
    knowledge, embedder, site = corpus
    old_base, new_base = "https://docs.example.com", "https://public.example.com"
    old, new = old_base + "/llms.txt", new_base + "/llms.txt"
    _three_pages(site, old_base)
    knowledge.sync_pages(url=old)
    knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    _mirror(site, old_base, new_base)
    binding = knowledge.inspect_page_source()
    before_rows = _rows(engine, binding)
    before_pages = {p.path: p for p in knowledge.list_pages().pages}
    assert len(before_pages) == 3
    calls = list(embedder.calls)

    report = knowledge.sync_pages(url=new)
    assert report.status == "completed" and report.updated == 3 and report.failed == 0 and report.unknown == 0
    assert embedder.calls == calls, "citation refresh must not embed documents"
    after_rows = _rows(engine, binding)
    assert after_rows[binding.vectors] == before_rows[binding.vectors]
    after_pages = {p.path: p for p in knowledge.list_pages().pages}
    assert set(after_pages) == set(before_pages)
    for path, page in after_pages.items():
        previous = before_pages[path]
        assert previous.url.startswith(old_base + "/") and page.url.startswith(new_base + "/")
        assert (page.revision, page.digest, page.index_fingerprint) == (
            previous.revision,
            previous.digest,
            previous.index_fingerprint,
        )
        assert page.filesystem_version == previous.filesystem_version + 1
        read = knowledge.read_page(path)
        assert read.url == page.url and read.revision == previous.revision
    grep = knowledge.grep_pages("Use")
    assert grep.matches and all(m.url.startswith(new_base + "/") for m in grep.matches)

    # Search embeds exactly the query text; that is the only embedding it may add.
    calls = list(embedder.calls)
    hits = knowledge.search_pages("Agent tools").results
    assert hits and all(h.url.startswith(new_base + "/") for h in hits)
    assert embedder.calls == calls + ["Agent tools"]
    docs = knowledge.search("Agent tools")
    assert docs and all(d.meta_data["url"].startswith(new_base + "/") for d in docs)
    assert embedder.calls == calls + ["Agent tools", "Agent tools"]

    # Control: changed content re-embeds only that page.
    calls = list(embedder.calls)
    site[new_base + "/team.md"] = "# Team\n\nChanged members.\n"
    assert knowledge.sync_pages(url=new).updated == 1
    new_calls = embedder.calls[len(calls) :]
    assert new_calls and all("Changed members" in c for c in new_calls)
    control_rows = _rows(engine, binding)
    untouched = {r for r in control_rows[binding.vectors] if '"/team.md"' not in r}
    assert untouched == {r for r in after_rows[binding.vectors] if '"/team.md"' not in r}

    # Control: an explicit public_url decides the citation host, still without embeddings.
    calls = list(embedder.calls)
    assert knowledge.sync_pages(url=new, public_url="https://cdn.example.com").updated == 3
    assert embedder.calls == calls
    assert all(p.url.startswith("https://cdn.example.com/") for p in knowledge.list_pages().pages)
    assert knowledge.inspect_page_source().source == new


def test_source_relocation_list_cursor_survives_dry_run_and_retry_but_not_apply(corpus):
    knowledge, _, site = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    _three_pages(site, "https://docs.example.com")
    knowledge.sync_pages(url=old)
    first = knowledge.list_pages(limit=1)
    cursor = first.next_cursor
    assert cursor

    knowledge.migrate_page_source(expected_source=old, target_source=new)
    second = knowledge.list_pages(limit=1, cursor=cursor)
    assert not second.restart_required and second.pages and second.pages[0].path != first.pages[0].path

    knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    stale = knowledge.list_pages(limit=1, cursor=cursor)
    assert stale.restart_required and stale.pages == () and stale.next_cursor is None

    renewed = knowledge.list_pages(limit=1)
    assert renewed.next_cursor
    assert not knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False).changed
    again = knowledge.list_pages(limit=1, cursor=renewed.next_cursor)
    assert not again.restart_required and again.pages
    assert knowledge.list_pages(limit=1, cursor=cursor).restart_required


def test_source_relocation_sync_waits_behind_a_held_migration_then_refuses_the_old_source(corpus):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from sqlalchemy import event

    knowledge, _, site = corpus
    old_base, new_base = "https://docs.example.com", "https://public.example.com"
    old, new = old_base + "/llms.txt", new_base + "/llms.txt"
    knowledge.sync_pages(url=old)
    _mirror(site, old_base, new_base)
    pages = knowledge._pages()
    entered, release, remove = _hold_before_row_lock(pages)
    polls, third_poll = [0], Event()

    def count_sync_polls(conn, cursor, statement, parameters, context, many):
        if "pg_try_advisory_lock(" in statement:
            polls[0] += 1
            if polls[0] >= 3:
                third_poll.set()

    event.listen(pages.engine, "before_cursor_execute", count_sync_polls)
    try:
        with ThreadPoolExecutor(2) as pool:
            holder = pool.submit(knowledge.migrate_page_source, expected_source=old, target_source=new, dry_run=False)
            assert entered.wait(5)
            sync = pool.submit(knowledge.sync_pages, url=old)
            assert third_poll.wait(5), "sync never polled the session lock"
            assert not sync.done(), "sync completed while the migration held the lock"
            release.set()
            assert holder.result(timeout=10).changed
            with pytest.raises(ValueError, match="another documentation source"):
                sync.result(timeout=15)
    finally:
        release.set()
        remove()
        event.remove(pages.engine, "before_cursor_execute", count_sync_polls)
    assert _advisory_locks(pages) == 0
    assert knowledge.inspect_page_source().source == new
    assert knowledge.sync_pages(url=new).status == "completed"


def test_source_relocation_readers_see_the_old_binding_until_commit(corpus):
    from concurrent.futures import ThreadPoolExecutor

    knowledge, _, _ = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before = knowledge.inspect_page_source()
    pages = knowledge._pages()
    entered, release, remove = _hold_after_update(pages)
    try:
        with ThreadPoolExecutor(1) as pool:
            holder = pool.submit(knowledge.migrate_page_source, expected_source=old, target_source=new, dry_run=False)
            assert entered.wait(5)
            # UPDATE executed but uncommitted: readers neither block nor observe it.
            assert knowledge.inspect_page_source() == before
            listing = knowledge.list_pages()
            assert listing.pages and not listing.restart_required
            assert knowledge.read_page("/agent.md").revision
            release.set()
            assert holder.result(timeout=10).changed
    finally:
        release.set()
        remove()
    assert knowledge.inspect_page_source().source == new


async def _until_capacity(check, seconds=8):
    import asyncio
    import time

    deadline = time.monotonic() + seconds
    while True:
        try:
            return check()
        except TimeoutError as exc:
            if "worker_capacity" not in str(exc) or time.monotonic() > deadline:
                raise
            await asyncio.sleep(0.05)


async def test_source_relocation_cancellation_after_update_rolls_back_and_frees_the_slot(corpus, monkeypatch):
    import asyncio

    import agno.knowledge.page._coordinator as coordinator
    from agno.utils.bounded import BoundedWorkers

    knowledge, _, _ = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before = knowledge.inspect_page_source()
    pages = knowledge._pages()
    monkeypatch.setattr(coordinator, "READ_WORKERS", BoundedWorkers(1, "page-relocation-test"))
    entered, release, remove = _hold_after_update(pages)
    try:
        task = asyncio.create_task(
            knowledge.amigrate_page_source(expected_source=old, target_source=new, dry_run=False)
        )
        while not entered.is_set():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # The worker still holds the only slot until it exits.
        with pytest.raises(TimeoutError, match="worker_capacity"):
            await knowledge.ainspect_page_source()
        release.set()
        after = await _until_capacity(knowledge.inspect_page_source)
    finally:
        release.set()
        remove()
    assert after == before, "cancellation observed after the UPDATE must roll back"
    assert _advisory_locks(pages) == 0
    assert (await knowledge.amigrate_page_source(expected_source=old, target_source=new, dry_run=False)).changed


async def test_source_relocation_cancellation_during_commit_still_commits(corpus, monkeypatch):
    import asyncio

    import agno.knowledge.page._coordinator as coordinator
    from agno.utils.bounded import BoundedWorkers

    knowledge, _, _ = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before = knowledge.inspect_page_source()
    pages = knowledge._pages()
    monkeypatch.setattr(coordinator, "READ_WORKERS", BoundedWorkers(1, "page-relocation-test"))
    entered, release, remove = _hold(pages, "commit")
    try:
        task = asyncio.create_task(
            knowledge.amigrate_page_source(expected_source=old, target_source=new, dry_run=False)
        )
        while not entered.is_set():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        release.set()
        after = await _until_capacity(knowledge.inspect_page_source)
    finally:
        release.set()
        remove()
    # The final budget check ran before commit, so the commit proceeds despite the caller's cancellation.
    assert after.source == new and after.revision == before.revision + 1
    assert _advisory_locks(pages) == 0
    retry = knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    assert not retry.changed and retry.after == after


def test_source_relocation_lost_commit_acknowledgement_converges_on_retry(corpus):
    from sqlalchemy import event

    knowledge, _, _ = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before = knowledge.inspect_page_source()
    pages = knowledge._pages()
    state = {"armed": False, "tripped": 0}

    # Simulates a client that loses the acknowledgement of a commit the server completed.
    # This is a DBAPI-level simulation, not transport loss.
    def wrap_commit(dbapi_connection, connection_record, connection_proxy):
        if getattr(dbapi_connection, "_relocation_test_wrapped", False):
            return
        real_commit = dbapi_connection.commit

        def commit():
            real_commit()
            if state["armed"]:
                state["tripped"] += 1
                raise RuntimeError("injected: commit acknowledged by the server, lost by the client")

        dbapi_connection.commit = commit
        dbapi_connection._relocation_test_wrapped = True

    event.listen(pages.engine, "checkout", wrap_commit)
    try:
        state["armed"] = True
        with pytest.raises(RuntimeError, match="lost by the client"):
            knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    finally:
        state["armed"] = False
        event.remove(pages.engine, "checkout", wrap_commit)
    assert state["tripped"] == 1
    after = knowledge.inspect_page_source()
    assert after.source == new and after.revision == before.revision + 1
    retry = knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    assert not retry.changed and retry.after == after
    assert _advisory_locks(pages) == 0


def test_source_relocation_capacity_limits_reject_without_touching_the_binding(corpus, monkeypatch):
    import time
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from sqlalchemy import event
    from sqlalchemy.exc import TimeoutError as PoolTimeout

    import agno.knowledge.page._coordinator as coordinator
    from agno.utils.bounded import BoundedWorkers

    knowledge, _, _ = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before = knowledge.inspect_page_source()
    pages = knowledge._pages()

    # Worker pool full: immediate rejection with no database statement.
    workers = BoundedWorkers(2, "page-relocation-test")
    monkeypatch.setattr(coordinator, "READ_WORKERS", workers)
    entered, release, statements = [Event(), Event()], Event(), [0]

    def count(conn, cursor, statement, parameters, context, many):
        statements[0] += 1

    def blocker(index, *, budget):
        entered[index].set()
        assert release.wait(10)

    event.listen(pages.engine, "before_cursor_execute", count)
    try:
        with ThreadPoolExecutor(2) as pool:
            holders = [pool.submit(workers.run_sync, blocker, i, seconds=10) for i in range(2)]
            assert all(e.wait(5) for e in entered)
            seen = statements[0]
            start = time.monotonic()
            with pytest.raises(TimeoutError, match="worker_capacity"):
                knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
            with pytest.raises(TimeoutError, match="worker_capacity"):
                knowledge.inspect_page_source()
            assert time.monotonic() - start < 1.0
            assert statements[0] == seen
            assert knowledge.list_pages().pages, "non-pooled synchronous readers still work"
            release.set()
            for holder in holders:
                holder.result(timeout=10)
    finally:
        release.set()
        event.remove(pages.engine, "before_cursor_execute", count)
    assert knowledge.inspect_page_source() == before

    # Connection pool exhausted: the raw pool timeout surfaces, binding unchanged.
    with ExitStack() as stack:
        for _ in range(knowledge._page_engine.pool.size()):
            stack.enter_context(knowledge._page_engine.connect())
        with pytest.raises(PoolTimeout):
            knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False)
    assert knowledge.inspect_page_source() == before
    assert knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=False).changed


_REJECTED_RELOCATION_TARGETS = [
    ("http://public.example.com/llms.txt", ValueError, "invalid_source_url"),
    ("https://user:secret@public.example.com/llms.txt", ValueError, "invalid_source_url"),
    ("https://public.example.com/llms.txt?x=1", ValueError, "invalid_source_url"),
    ("https://public.example.com/llms.txt#frag", ValueError, "invalid_source_url"),
    ("https://public.example.com:8443/llms.txt", ValueError, "invalid_source_port"),
    ("https://public.example.com:abc/llms.txt", ValueError, "Port could not be cast"),
    ("https://public.example.com/llms .txt", ValueError, "invalid_source_url"),
    ("https://public.example.com/llms\ttxt", ValueError, "invalid_source_url"),
    ("https://public.example.com/../llms.txt", InvalidPathError, "not allowed"),
    ("https://public.example.com/a%2fllms.txt", ValueError, "invalid_page_encoding"),
    ("https://public.example.com/a\\llms.txt", ValueError, "invalid_page_path"),
    ("https://public.example.com/other.txt", ValueError, "must preserve the discovery path"),
    ("https://public.example.com/llms.txt/", ValueError, "must preserve the discovery path"),
    ("https://public.example.com/llms%2Etxt", ValueError, "must preserve the discovery path"),
    ("https://public.example.com/LLMS.txt", ValueError, "must preserve the discovery path"),
    (123, ValueError, "invalid_source_url"),
]


@pytest.mark.parametrize(
    "target, exc, message", _REJECTED_RELOCATION_TARGETS, ids=[repr(t[0]) for t in _REJECTED_RELOCATION_TARGETS]
)
def test_source_relocation_rejects_invalid_targets_with_documented_errors(corpus, target, exc, message):
    knowledge, _, _ = corpus
    old = "https://docs.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before = knowledge.inspect_page_source()
    with pytest.raises(exc, match=message):
        knowledge.migrate_page_source(expected_source=old, target_source=target, dry_run=False)
    assert knowledge.inspect_page_source() == before


def _url_of_size(total_bytes, multibyte=False):
    prefix, suffix = "https://", ".example.com/llms.txt"
    host_bytes = total_bytes - len(prefix) - len(suffix)
    if multibyte:
        wide = "é" * (host_bytes // 4)
        host = wide + "a" * (host_bytes - len(wide.encode("utf-8")))
    else:
        host = "a" * host_bytes
    url = prefix + host + suffix
    assert len(url.encode("utf-8")) == total_bytes
    return url


def test_source_relocation_accepts_equivalent_spellings_and_size_boundaries(corpus):
    knowledge, _, _ = corpus
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    knowledge.sync_pages(url=old)
    before = knowledge.inspect_page_source()
    # expected_source position: hostname case and an empty query or fragment are recognized.
    assert (
        knowledge.migrate_page_source(expected_source="https://Docs.Example.com/llms.txt", target_source=new).before
        == before
    )
    assert knowledge.migrate_page_source(expected_source=old + "?", target_source=new).before == before
    assert knowledge.migrate_page_source(expected_source=old + "#", target_source=new).before == before
    with pytest.raises(ValueError, match="does not match"):
        knowledge.migrate_page_source(expected_source="https://docs.example.com:443/llms.txt", target_source=new)
    # target_source position: an explicit :443 is accepted and preserved verbatim.
    plan = knowledge.migrate_page_source(expected_source=old, target_source="https://public.example.com:443/llms.txt")
    assert plan.target_source == "https://public.example.com:443/llms.txt" and not plan.changed
    for multibyte in (False, True):
        for size in (2047, 2048):
            assert knowledge.migrate_page_source(
                expected_source=old, target_source=_url_of_size(size, multibyte)
            ).dry_run
        with pytest.raises(ValueError, match="invalid_source_url"):
            knowledge.migrate_page_source(expected_source=old, target_source=_url_of_size(2049, multibyte))
    for bad in ("false", "true", 0, 1, None):
        with pytest.raises(ValueError, match="dry_run must be a boolean"):
            knowledge.migrate_page_source(expected_source=old, target_source=new, dry_run=bad)
    assert knowledge.inspect_page_source() == before


_DEMO_DIR = "cookbook/05_agent_os/27_public_pages"

# Seeds the cookbook's own namespace inside the disposable test database: the demo
# module's Knowledge, a stub embedder instead of OpenAI, an in-memory site instead
# of page fetching. Runs in a subprocess so the demo import never enters this process.
_SEED_DEMO = """
import sys
sys.path.insert(0, sys.argv[1])
from agno.knowledge.embedder.base import Embedder
from agno.knowledge.page._source import PageSource
from public_pages import knowledge

class StubEmbedder(Embedder):
    dimensions = 1536
    def __init__(self):
        super().__init__(dimensions=1536)
    def get_embedding(self, text, *, timeout=30):
        return [0.001] * 1536

site = {
    "https://docs.example.com/llms.txt": "- [Agent](https://docs.example.com/agent.md)",
    "https://docs.example.com/agent.md": "# Agent\\n\\nUse Agent with tools.\\n",
}
PageSource.fetch = lambda self, url, max_bytes: site[url]
knowledge.vector_db.embedder = StubEmbedder()
knowledge.setup()
print("SEEDED", knowledge.sync_pages(url="https://docs.example.com/llms.txt").updated)
"""


def test_source_relocation_cli_reports_each_outcome_and_keeps_setup_visible(corpus, engine):
    import subprocess
    import sys
    from pathlib import Path

    pytest.importorskip("fastmcp")
    pytest.importorskip("openai")
    root = Path(__file__).resolve().parents[5]
    cli = str(root / _DEMO_DIR / "migrate_page_source.py")
    demo = str(root / _DEMO_DIR / "public_pages.py")
    old, new = "https://docs.example.com/llms.txt", "https://public.example.com/llms.txt"
    env = {
        **os.environ,
        "PAGE_DEMO_DB_URL": engine.url.render_as_string(hide_password=False),
        "OPENAI_API_KEY": "not-a-real-key",
        "PAGE_DEMO_INDEX_URL": old,
        "AGNO_TELEMETRY": "false",
    }

    def run(*argv, **overrides):
        return subprocess.run(
            [sys.executable, *argv], capture_output=True, text=True, timeout=120, env={**env, **overrides}
        )

    def binding():
        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT source, revision FROM fs.agno_fs_knowledge WHERE namespace = 'public-page-demo'")
            ).one_or_none()
        return None if row is None else tuple(row)

    # --help parses and exits before the demo import; a closed port proves no connection.
    helped = run(cli, "--help", PAGE_DEMO_DB_URL="postgresql+psycopg://ai:ai@127.0.0.1:1/nope")
    assert helped.returncode == 0 and "Calls Knowledge.setup()" in helped.stdout, helped.stderr

    # Fresh storage: the dry run still runs setup (schema created) and then rejects the unbound namespace.
    assert binding() is None
    unbound = run(cli, old, new)
    assert unbound.returncode == 1 and "does not match" in unbound.stderr
    assert "setup runs before inspection" in unbound.stdout and "Dry run" not in unbound.stdout
    assert binding() == (None, 0)

    seeded = run("-c", _SEED_DEMO, str(root / _DEMO_DIR))
    assert seeded.returncode == 0 and "SEEDED 1" in seeded.stdout, seeded.stderr
    source, revision = binding()
    assert source == old

    dry = run(cli, old, new)
    assert dry.returncode == 0, dry.stderr
    assert "Dry run: no source relocation was applied" in dry.stdout and "--apply" in dry.stdout
    assert "Relocation applied" not in dry.stdout
    assert binding() == (old, revision)

    applied = run(cli, old, new, "--apply")
    assert applied.returncode == 0, applied.stderr
    assert "Relocation applied" in applied.stdout and "PAGE_DEMO_INDEX_URL" in applied.stdout
    assert binding() == (new, revision + 1)

    again = run(cli, old, new, "--apply")
    assert again.returncode == 0, again.stderr
    assert "already points to the target; no additional binding change" in again.stdout
    assert "Relocation applied" not in again.stdout
    assert binding() == (new, revision + 1)

    dry_current = run(cli, old, new)
    assert dry_current.returncode == 0, dry_current.stderr
    assert "Dry run" in dry_current.stdout and "already points to the target" in dry_current.stdout
    assert "--apply" not in dry_current.stdout
    assert binding() == (new, revision + 1)

    invalid = run(cli, new, "http://public.example.com/llms.txt", "--apply")
    assert invalid.returncode == 1 and "invalid_source_url" in invalid.stderr
    assert "Relocation applied" not in invalid.stdout and "Dry run" not in invalid.stdout
    assert binding() == (new, revision + 1)

    # A producer still configured with the old source is refused, not silently rewritten.
    stale_sync = run(demo, "sync")
    assert stale_sync.returncode == 1 and "another documentation source" in stale_sync.stderr
    assert binding() == (new, revision + 1)


@pytest.mark.parametrize("asynchronous", [False, True])
def test_native_sync_progress_stream_counts_and_terminal_partial_status(corpus, asynchronous):
    import asyncio

    from agno.knowledge.page import PageSyncProgress, SyncReport

    knowledge, embedder, site = corpus

    def collect():
        if not asynchronous:
            return list(knowledge.stream_sync_pages(url="https://docs.example.com/llms.txt"))

        async def events():
            return [event async for event in knowledge.astream_sync_pages(url="https://docs.example.com/llms.txt")]

        return asyncio.run(events())

    events = collect()
    assert isinstance(events[-1], SyncReport) and events[-1].updated == 1
    progress = [event for event in events if isinstance(event, PageSyncProgress)]
    assert progress[0].stage == "waiting"
    assert any(event.stage == "discovered" and event.discovered == 1 for event in progress)
    assert any(event.processed == 1 and event.updated == 1 for event in progress)
    site["https://docs.example.com/agent.md"] += "\nChanged content.\n"
    embedder.fail = True
    events = collect()
    assert isinstance(events[-1], SyncReport)
    assert events[-1].status == "partial" and events[-1].failed == 1
    assert any(isinstance(event, PageSyncProgress) and event.failed == 1 for event in events)


@pytest.mark.parametrize("asynchronous", [False, True])
def test_failed_progress_observer_does_not_fail_publication(corpus, asynchronous):
    import asyncio

    knowledge, _, _ = corpus
    seen = []

    def observer(event):
        seen.append(event)
        raise RuntimeError("observer failed")

    kwargs = dict(url="https://docs.example.com/llms.txt", on_progress=observer)
    report = asyncio.run(knowledge.async_sync_pages(**kwargs)) if asynchronous else knowledge.sync_pages(**kwargs)
    assert report.updated == 1 and report.status == "completed"
    assert len(seen) == 1


@pytest.fixture
def docs_site(engine, monkeypatch):
    """A fresh schema and deterministic subpath site, with no network or paid embeddings."""
    from agno.knowledge import DocsKnowledge

    db = PostgresDb(db_engine=engine, db_schema="docs_" + uuid4().hex[:10])
    base = "https://example.org/guide"
    site = {
        base + "/llms.txt": "- [Agent](agent.md)\n- [Tools](tools.md)",
        base + "/agent.md": "# Agent\n\nUse Agent with tools.\n",
        base + "/tools.md": "# Tools\n\nCall a function.\n",
    }
    monkeypatch.setattr(PageSource, "fetch", lambda self, url, max_bytes: site[url])
    docs = DocsKnowledge(
        db=db, name="Manual", url=base, public_url="https://public.example.org/docs/", embedder=RecordingEmbedder()
    )
    return docs, site


@pytest.mark.asyncio
async def test_preview_discovery_without_publication(docs_site, monkeypatch):
    from sqlalchemy import inspect

    from agno.knowledge import DocsKnowledge

    docs, site = docs_site
    db = docs.db
    index = docs.index_url
    embedder = docs.vector_db.embedder
    tables = inspect(db.db_engine).get_table_names(schema=db.db_schema)
    empty = docs.preview_refresh(reindex=True)
    assert (empty.published, empty.discovered, empty.new, empty.needs_inspection) == (0, 2, 2, 0)
    assert empty.complete and empty.reindex and not empty.shrink_blocked
    assert await docs._apublished_page_count() == 0
    assert not embedder.calls and inspect(db.db_engine).get_table_names(schema=db.db_schema) == tables

    site[index] += "\n- [Extra](extra.md)"
    site[docs.url + "/extra.md"] = "# Extra\n\nMore information."
    assert docs.refresh().updated == 3
    before = docs.inspect_page_source()
    calls = list(embedder.calls)
    fetched = []

    def fetch(self, url, max_bytes):
        fetched.append(url)
        return site[url]

    monkeypatch.setattr(PageSource, "fetch", fetch)
    site[index] = "- [Agent](agent.md)\n- [New](new.md)"
    # A process which has never called setup must still see the published catalog.
    other = DocsKnowledge(db=db, name=docs.name, url=docs.url, public_url=docs.public_url, embedder=embedder)
    preview = await other.apreview_refresh()
    assert (preview.published, preview.discovered, preview.new, preview.needs_inspection) == (3, 2, 1, 1)
    assert preview.potentially_removed == 2 and not preview.shrink_blocked
    assert fetched == [index]
    site[index] = "- [Agent](agent.md)"
    assert docs.preview_refresh().shrink_blocked
    assert not docs.preview_refresh(force=True).shrink_blocked
    site[index] += "\n- [Bad](https://private.example.org/leak?token=secret)"
    partial = await docs.apreview_refresh()
    assert not partial.complete and partial.errors == ("incomplete_discovery", "invalid_index_entry")
    assert partial.potentially_removed is None and partial.issue_count and "secret" not in partial.model_dump_json()
    site[index] = ""
    failure = docs.preview_refresh(force=True)
    assert failure.discovered == 0 and not failure.complete and failure.errors == ("discovery_failed", "empty_index")
    assert failure.potentially_removed is None and failure.shrink_blocked is True
    assert set(fetched) == {index} and calls == embedder.calls
    assert docs.inspect_page_source() == before and await docs._apublished_page_count() == 3


def test_redirected_docs_index_preserves_published_section(engine, monkeypatch):
    import httpx

    from agno.knowledge import DocsKnowledge
    from agno.os.services.knowledge import _validate_discovery

    db = PostgresDb(db_engine=engine, db_schema="docs_" + uuid4().hex[:10])
    docs = DocsKnowledge(db=db, url="https://docs.example.org", embedder=RecordingEmbedder())
    index = "- [Home](/home.md)\n- [Pricing](/pricing.md)\n- [SDK](_llms/sdk.md)\n- [Note](_snippets/note.md)"
    section = "- [Setup](/setup.md)\n- [Usage](/usage.md)"
    site = {"/llms.txt": index, "/_llms/sdk.md": section}
    seen = []

    def handle(request):
        path = request.url.path
        seen.append(path)
        if path == "/llms.txt" and path not in site:
            return httpx.Response(307, headers={"location": "/docs/llms.txt"})
        if path in site:
            return httpx.Response(200, text=site[path])
        if path in ("/home.md", "/pricing.md", "/setup.md", "/usage.md"):
            return httpx.Response(200, text="# Guide\n\nDetails for " + path)
        return httpx.Response(404)

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(PageSource, "_request_url", lambda self, url, parts: url)
    assert docs.refresh().updated == 4
    before = docs.inspect_page_source()
    site = {
        "/docs/llms.txt": index,
        "/docs/_llms/sdk.md": section + "\n- [Example](_snippets/example.md)\n- [Export](llms-full.txt)",
        "/docs/_snippets/note.md": "# Fragment",
        "/docs/_llms/_snippets/example.md": "# Example",
    }
    seen.clear()

    preview = docs.preview_refresh()
    assert seen == ["/llms.txt", "/docs/llms.txt", "/docs/_llms/sdk.md"]
    assert preview.complete and preview.needs_inspection == 4
    assert preview.new == preview.potentially_removed == 0
    report = docs.refresh(validate_discovery=_validate_discovery)
    assert report.status == "unchanged" and report.deleted == 0
    assert not any("/_snippets/" in path or path.endswith("/llms-full.txt") for path in seen)
    assert docs.inspect_page_source() == before

    # Even at the count guard's cutoff, a missing section must prevent pruning.
    del site["/docs/_llms/sdk.md"]
    partial = docs.preview_refresh()
    assert not partial.complete and partial.potentially_removed is None
    report = docs.refresh(validate_discovery=_validate_discovery)
    assert report.status == "partial" and report.deleted == 0
    assert docs.inspect_page_source() == before


@pytest.mark.asyncio
async def test_preview_does_not_take_refresh_capacity(docs_site, monkeypatch):
    import asyncio
    from threading import Barrier, Event

    docs, site = docs_site
    await docs.asetup()
    started, release = Barrier(3, timeout=5), Event()

    def fetch(self, url, max_bytes):
        if self.index_only:
            started.wait()
            release.wait(10)
        return site[url]

    monkeypatch.setattr(PageSource, "fetch", fetch)
    first = asyncio.create_task(docs.apreview_refresh())
    second = asyncio.create_task(asyncio.to_thread(docs.preview_refresh))
    try:
        await asyncio.to_thread(started.wait)
        assert (await docs.arefresh()).updated == 2
    finally:
        release.set()
        await asyncio.gather(first, second)


@pytest.mark.parametrize("broken", ["https://[bad/secret", "//[bad/secret"])
def test_large_preview_preserves_valid_links_on_malformed_url(docs_site, broken):
    docs, site = docs_site
    site[docs.index_url] = "\n".join([f"- [Guide {n}](guide/{n}.md)" for n in range(4122)] + [f"- [Bad]({broken})"])
    preview = docs.preview_refresh()
    assert not preview.complete and preview.discovered == preview.new == 4122
    assert preview.issue_count == 1 and "invalid_index_entry" in preview.errors
    assert preview.potentially_removed is None and not docs.vector_db.embedder.calls
    assert "secret" not in preview.model_dump_json()


@pytest.mark.parametrize(
    "entry",
    [
        "- [Broken](//[bad/secret)",
        "- [Broken](https://[bad/secret)",
        "- [Start]()",
        "- [Start](/start.md",
        "- [Start](https://www.example.org:bad/start.md)",
        "- [Start](//www.example.org:65536/start.md)",
    ],
)
def test_malformed_website_index_cannot_prune_pages_on_restart(website_site, entry):
    from agno.knowledge import WebsiteKnowledge
    from agno.os.services.knowledge import _validate_discovery

    website, site = website_site
    assert website.refresh().updated == 3
    site["/llms.txt"] = entry
    site["/pricing"] = "<main>Pricing</main>"
    del site["/start.md"]
    # The sitemap still supplies two pages. Read their published metadata without setup.
    restarted = WebsiteKnowledge(db=website.db, url=website.url, embedder=RecordingEmbedder())
    preview = restarted.preview_refresh()
    assert (preview.published, preview.discovered, preview.needs_inspection) == (3, 2, 2)
    assert not restarted.vector_db.embedder.calls
    report = restarted.refresh(validate_discovery=_validate_discovery)
    assert report.status == "partial" and report.deleted == 0
    assert "Installation instructions" in restarted.read_tool().invoke(path="/start.md").content
    assert not preview.complete and preview.issue_count and preview.potentially_removed is None
    assert "website_discovery_issue" in preview.errors


def test_anchor_only_website_index_uses_sitemap(website_site):
    website, site = website_site
    assert website.refresh().updated == 3
    site["/llms.txt"] = "# Example\n- [Intro](#intro)\n- [Usage](#usage)"
    site["/pricing"] = "<main>Pricing</main>"
    del site["/start.md"]
    preview = website.preview_refresh()
    assert preview.complete and not preview.errors and preview.potentially_removed == 1
    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1


def test_website_preview_does_not_count_unchecked_export_as_removals(website_site):
    website, site = website_site
    site["/llms-full.txt"] = "\n".join(f"# Guide {i}\nURL: {website.url}/guide/{i}\nDetails." for i in range(6))
    assert website.refresh().updated == 9
    preview = website.preview_refresh()
    assert preview.published == 9 and preview.discovered == 3
    assert not preview.complete and "export_skipped" in preview.errors
    assert preview.shrink_blocked is None and preview.potentially_removed is None
    assert website.refresh().status == "unchanged"


def test_website_preview_skips_bodies_exports_and_removal_checks(website_site, monkeypatch):
    from agno.knowledge.reader.utils import public_fetch

    website, site = website_site
    website.refresh()
    before = website.inspect_page_source()
    downloaded = []
    original = public_fetch._fetch

    async def fetch(target, max_bytes, **kwargs):
        downloaded.append(target.removeprefix(website.url))
        return await original(target, max_bytes, **kwargs)

    monkeypatch.setattr(public_fetch, "_fetch", fetch)
    site["/llms.txt"] = "- [New](/other.md)"
    preview = website.preview_refresh()
    assert preview.published == 3 and preview.new == 1 and preview.needs_inspection == 2
    assert preview.potentially_removed == 1
    site.clear()
    assert not website.preview_refresh().complete
    assert downloaded and set(downloaded) <= {
        "/llms.txt",
        "/robots.txt",
        "/sitemap.xml",
        "/sitemap.md",
        "/sitemap_index.xml",
    }
    assert before == website.inspect_page_source()


@pytest.mark.asyncio
async def test_docs_knowledge_refresh_and_revision_reads(docs_site):
    from agno.knowledge.page import SyncReport

    docs, site = docs_site
    events, counts = [], []
    report = await docs.arefresh(on_progress=events.append, validate_discovery=lambda n, old: counts.append((n, old)))
    assert report.updated == 2 and counts == [(2, 0)]
    assert any(event.stage == "publishing" and event.processed == 2 for event in events)
    embedder = docs.vector_db.embedder
    assert len(embedder.calls) == 2
    assert docs.refresh().status == "unchanged" and len(embedder.calls) == 2
    assert list(docs.stream_refresh(reindex=True))[-1].updated == 2 and len(embedder.calls) == 4
    terminal = [event async for event in docs.astream_refresh()][-1]
    assert isinstance(terminal, SyncReport) and terminal.status == "unchanged"
    assert len(embedder.calls) == 4

    hit = (await docs.asearch_pages("Agent")).results[0]
    assert hit.path == "/agent.md" and hit.url == "https://public.example.org/docs/agent"
    assert docs.search("Agent")[0].meta_data["revision"] == hit.revision
    assert (await docs.asearch("Agent"))[0].meta_data["url"] == hit.url
    assert docs.read_page(hit.path).url == hit.url
    assert (await docs.aread_page(hit.path, max_chars=3)).truncated
    assert await docs.aread_full_page(hit.path, revision=hit.revision, max_chars=3) is None
    assert docs.read_full_page(hit.path, revision=hit.revision) == site[docs.url + hit.path]
    assert (await docs.alist_pages()).pages[0].url == hit.url
    assert docs.grep_pages("Agent") == await docs.agrep_pages("Agent")
    assert "Use Agent" in docs.filesystem.run_command("cat /agent")
    assert (await docs.filesystem.arun_command_result("rm /agent")).is_error
    assert docs.get_tools(page_results=True, transport="mcp")[0].entrypoint(query="Agent").results[0] == hit
    assert (
        "Use Agent"
        in docs.filesystem.tools(transport="mcp").functions["query_pages"].entrypoint(command="cat /agent").text
    )

    site[docs.url + hit.path] = "# Agent\n\nChanged content.\n"
    site[docs.index_url] = "- [Agent](agent.md)\n- [Bad](https://other.example.org/bad.md)"
    partial = docs.refresh()
    assert partial.status == "partial" and partial.updated == 1 and partial.deleted == 0
    assert len(docs.list_pages().pages) == 2
    assert "Changed content" in await docs.filesystem.arun_command("cat /agent")
    with pytest.raises(PageChanged):
        await docs.aread_full_page(hit.path, revision=hit.revision)
    site[docs.index_url] = "- [Agent](agent.md)"
    assert (await docs.arefresh()).deleted == 1


def test_docs_knowledge_namespace_and_catalog_isolation(docs_site):
    from agno.knowledge import DocsKnowledge

    first, site = docs_site
    first.refresh()
    other = DocsKnowledge(db=first.content_db, id="other", name=first.name, url=first.url, embedder=RecordingEmbedder())
    site[first.index_url] = "- [Other](other.md)"
    site[first.url + "/other.md"] = "# Other\n\nAnother page.\n"
    assert other.refresh().updated == 1
    assert {hit.path for hit in other.search_pages("Agent").results} == {"/other.md"}
    assert {page.path for page in first.list_pages().pages} == {"/agent.md", "/tools.md"}
    assert first.get_content(limit=1)[1] == 3 and other.get_content()[1] == 2
    foreign_id = first.list_pages().pages[0].content_id
    assert other.get_content_by_id(foreign_id) is None
    assert other.get_content_status(foreign_id)[0] is None
    # User-partitioned files with the same path are outside the shared publication.
    first.page_store.backend.write(first.page_store.namespace, "agent.md", "Private", user_id="alice")
    assert "Private" not in first.read_full_page("/agent")
    assert len(first.list_pages().pages) == 2
    assert len(first.search_pages("Agent").results) == 2
    other.name = "New display name"
    assert other.get_content()[1] == 2
    moved = DocsKnowledge(
        db=first.content_db, id=other.id, url="https://elsewhere.example.org", embedder=RecordingEmbedder()
    )
    for operation in (moved.setup, moved.list_pages, moved.get_content, moved.refresh):
        with pytest.raises(ValueError, match="bound to another documentation source"):
            operation()


@pytest.mark.asyncio
async def test_docs_knowledge_first_read_prepares_storage_without_fetching(docs_site, monkeypatch):
    from agno.knowledge import DocsKnowledge

    docs, _ = docs_site
    docs.refresh()
    monkeypatch.setattr(PageSource, "fetch", lambda *args: pytest.fail("serving fetched the site"))

    def replica():
        return DocsKnowledge(db=docs.content_db, url=docs.url, embedder=RecordingEmbedder())

    assert "Use Agent" in replica().read_full_page("/agent")
    assert (await replica().asearch("Agent"))[0].meta_data["path"] == "/agent.md"
    assert "Use Agent" in await replica().filesystem.arun_command("cat /agent")
    assert (await replica().aget_content())[1] == 3


@pytest.mark.asyncio
async def test_docs_knowledge_shared_catalog_mutations(docs_site):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from agno.db.schemas.knowledge import KnowledgeRow
    from agno.knowledge.content import Content
    from agno.os.routers.knowledge import get_knowledge_router

    docs, _ = docs_site
    docs.refresh()
    before = docs.list_pages()
    rows, count = docs.get_content()
    assert count == 3
    ordinary = Knowledge(content_db=docs.content_db)
    app = FastAPI()
    app.include_router(get_knowledge_router([ordinary]))

    with TestClient(app) as client:
        for row in rows:
            path = "/knowledge/content/" + row.id
            assert client.delete(path).status_code == 400
            assert client.patch(path, data={"name": "changed"}).status_code == 400
            assert client.post(path + "/refresh").status_code == 400
            assert not ordinary.remove_content_by_id(row.id)
            assert not await ordinary.aremove_content_by_id(row.id)
            assert ordinary.patch_content(Content(id=row.id, name="changed")) is None
            assert await ordinary.apatch_content(Content(id=row.id, name="changed")) is None

        plain = KnowledgeRow(name="Ordinary", description="Uploaded file", type="text")
        docs.content_db.upsert_knowledge_content(plain)
        assert client.delete("/knowledge/content").status_code == 200
        assert ordinary.get_content_by_id(plain.id) is None
        docs.content_db.upsert_knowledge_content(plain)
        assert ordinary.remove_all_content()
        assert ordinary.get_content_by_id(plain.id) is None

    assert docs.get_content()[1] == 3 and docs.list_pages() == before
    assert all(docs.get_content_by_id(row.id).name == row.name for row in rows)
    assert docs.search_pages("Agent").results[0].path == "/agent.md"


def test_docs_knowledge_recovers_metadata_on_repeated_failure(docs_site):
    docs, site = docs_site
    del site[docs.url + "/tools.md"]
    assert docs.refresh().failed == 1
    failed = next(row for row in docs.get_content()[0] if row.name == "Tools")
    db = docs.content_db
    row = db.get_knowledge_content(failed.id)
    del row.metadata["_agno"]["namespace"]
    db.upsert_knowledge_content(row)
    assert docs.get_content_by_id(failed.id) is None
    assert docs.refresh().failed == 1
    assert docs.get_content()[1] == 3
    assert docs.get_content_status(failed.id)[1] == "page_sync_failed"


@pytest.mark.parametrize("profile", ["markdown", "fumadocs", "mintlify"])
def test_docs_knowledge_normalization_and_index_changes(docs_site, profile):
    from agno.knowledge import DocsKnowledge
    from agno.knowledge.page import DocumentationMarkdown

    docs, site = docs_site
    site[docs.index_url] = "- [Agent](agent.md)"
    raw = 'import Example from "./example"\n\n# Agent\n\nAgent &amp; tools.\n'
    site[docs.url + "/agent.md"] = raw
    embedder = docs.vector_db.embedder
    opts = dict(db=docs.content_db, url=docs.url, embedder=embedder)
    selected = DocsKnowledge(**opts, format=profile)
    assert selected.refresh().updated == 1
    assert selected.read_full_page("/agent") == DocumentationMarkdown(profile=profile)(raw, path="/agent.md")
    previous = list(embedder.calls)
    assert DocsKnowledge(**opts, format=profile).refresh().status == "unchanged"
    assert embedder.calls == previous
    changed = "markdown" if profile != "markdown" else "fumadocs"
    assert DocsKnowledge(**opts, format=changed).refresh().updated == 1
    assert len(embedder.calls) > len(previous)


@pytest.mark.asyncio
async def test_docs_knowledge_adopts_legacy_index_without_embedding(engine, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from agno.fs.db import DbFileSystem
    from agno.knowledge import DocsKnowledge
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.page import DocumentationMarkdown, PageSearchConfig
    from agno.vectordb.pgvector import HNSW, SearchType

    db = PostgresDb(db_engine=engine)

    def embed(input, dimensions, **kwargs):
        assert dimensions == 1536
        return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=[0.5] * dimensions) for i in range(len(input))])

    client = Mock()
    client.with_options.return_value.embeddings.create.side_effect = embed
    monkeypatch.setattr(OpenAIEmbedder, "client", property(lambda self: client))
    base = "https://docs.example.org"
    source = base + ":443"
    raw = 'export const value = "keep"\n\n# Agent\n\nAgent &amp; tools.\n'
    site = {source + "/llms.txt": "- [Agent](/agent.md)", source + "/agent.md": raw}
    monkeypatch.setattr(PageSource, "fetch", lambda self, url, max_bytes: site[url])

    def storage():
        return dict(
            page_store=FileSystem(
                DbFileSystem(db=db, table_name="docs_files", db_schema="ai"),
                namespace="agno-docs",
                max_file_bytes=4 * 1024**2,
                max_namespace_bytes=256 * 1024**2,
            ),
            vector_db=PgVector(
                db=db,
                table_name="docs_knowledge",
                search_type=SearchType.hybrid,
                vector_index=HNSW(ef_search=200),
                embedder=OpenAIEmbedder(id="text-embedding-3-small", dimensions=1536),
            ),
            page_search=PageSearchConfig(
                enable_seqscan=False,
                parallel_setup_cost=0,
                parallel_tuple_cost=0,
                max_parallel_workers_per_gather=4,
                min_parallel_table_scan_size=0,
            ),
        )

    transform = DocumentationMarkdown(profile="fumadocs", strip_esm=False)
    legacy = Knowledge(name="Docs Knowledge", content_db=db, **storage())
    legacy.setup()
    assert (
        legacy.sync_pages(url=source + "/llms.txt", public_url=base, transform=transform, index_version="1").updated
        == 1
    )
    client.with_options.return_value.embeddings.create.assert_called_once()
    client.reset_mock()
    before, binding = legacy.list_pages(), legacy.inspect_page_source()
    docs = DocsKnowledge(
        id="agno-docs", name="Agno Docs", db=db, url=source, transform=transform, index_version="1", **storage()
    )
    assert docs._pages().lock_key == legacy._pages().lock_key
    assert (await docs.arefresh()).status == "unchanged"
    client.with_options.assert_not_called()
    assert await docs.ainspect_page_source() == binding
    assert await docs.alist_pages() == before and (await docs.aget_content())[1] == 2
    assert "export const" in docs.read_full_page("/agent", revision=before.pages[0].revision)
    assert docs.search_pages("Agent").results[0].revision == before.pages[0].revision


@pytest.mark.asyncio
async def test_docs_knowledge_detects_legacy_filesystem_on_setup(docs_site):
    from agno.fs.errors import SchemaOutdatedError

    docs, _ = docs_site
    docs.refresh()
    table = docs.page_store.backend.table.fullname
    with docs.content_db.db_engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} DROP COLUMN user_id"))
        conn.execute(text(f"ALTER TABLE {table} ADD PRIMARY KEY (namespace, path)"))
    with pytest.raises(SchemaOutdatedError, match="upgrade_schema"):
        await docs.asetup()
    with pytest.raises(SchemaOutdatedError, match="upgrade_schema"):
        docs.setup()


def test_docs_knowledge_concurrent_first_refresh(docs_site):
    from concurrent.futures import ThreadPoolExecutor

    docs, _ = docs_site
    counts = []

    def run():
        return docs.refresh(validate_discovery=lambda n, old: counts.append((n, old)))

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(run) for _ in range(2)]
        assert sorted(f.result().updated for f in futures) == [0, 2]
    assert counts == [(2, 0), (2, 2)] and len(docs.vector_db.embedder.calls) == 2


def test_agentos_replicas_prepare_empty_storage_without_indexing(docs_site, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from unittest.mock import Mock

    from fastapi.testclient import TestClient
    from sqlalchemy import event

    from agno.knowledge import DocsKnowledge
    from agno.os import AgentOS

    docs, _ = docs_site
    fetch = Mock(side_effect=AssertionError("startup fetched a page"))
    monkeypatch.setattr(PageSource, "fetch", fetch)
    create_sessions = Barrier(2)

    def start_replica():
        db = PostgresDb(db_engine=create_engine(docs.db.db_engine.url), db_schema=docs.db.db_schema)

        @event.listens_for(db.db_engine, "before_cursor_execute")
        def race_create(conn, cursor, statement, parameters, context, executemany):
            # Both replicas have passed checkfirst. The losing CREATE must
            # resolve the winner and keep provisioning the remaining tables.
            if statement.strip().startswith(f"CREATE TABLE {db.db_schema}.{db.session_table_name} "):
                create_sessions.wait(timeout=10)

        embedder = RecordingEmbedder()
        collection = DocsKnowledge(db=db, url=docs.url, embedder=embedder)
        app = AgentOS(knowledge=[collection], telemetry=False).get_app()
        assert not collection._page_ready
        with TestClient(app):
            assert collection._page_ready
            assert not collection.list_pages().pages
            assert db._get_cached_table("tool_results", db.tool_results_table_name) is not None
        assert collection._page_engine.pool.checkedin() == 0
        assert not embedder.calls

    with ThreadPoolExecutor(max_workers=2) as workers:
        replicas = [workers.submit(start_replica) for _ in range(2)]
        for replica in replicas:
            replica.result()
    fetch.assert_not_called()


@pytest.mark.parametrize("target", ["knowledge_table_name", "versions_table_name"])
def test_agentos_page_setup_loses_create_to_service_without_pages(docs_site, target):
    from fastapi.testclient import TestClient
    from sqlalchemy import event

    from agno.db.migrations.manager import MigrationManager
    from agno.db.postgres._bounded import bounded_engine
    from agno.os import AgentOS

    docs, _ = docs_site
    db = docs.db
    peer = PostgresDb(db_engine=db.db_engine, db_schema=db.db_schema)
    docs._page_engine = bounded_engine(db.db_engine, capacity=8)
    created_by_peer = False

    @event.listens_for(docs._page_engine, "before_cursor_execute")
    def provision_peer(conn, cursor, statement, parameters, context, executemany):
        nonlocal created_by_peer
        # The page service has checked that the table is absent. Let a worker win the CREATE.
        if statement.strip().startswith(f"CREATE TABLE {db.db_schema}.{getattr(db, target)} "):
            peer._create_all_tables()
            created_by_peer = True

    with TestClient(AgentOS(knowledge=[docs], telemetry=False).get_app()):
        assert created_by_peer and docs._page_ready
        assert (
            db.get_latest_schema_version(db.knowledge_table_name) == MigrationManager(db).latest_schema_version.public
        )


def _create_pre_v3_catalog(db):
    db._create_all_tables()
    with db.db_engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {db.db_schema}.{db.knowledge_table_name} DROP COLUMN user_id"))
    db.upsert_schema_version(db.knowledge_table_name, "2.5.6")


@pytest.mark.parametrize("target", ["all", "postgres"])
def test_agentos_migrates_each_catalog_when_schemas_share_a_database_id(engine, target):
    from fastapi.testclient import TestClient

    from agno.knowledge import DocsKnowledge
    from agno.os import AgentOS

    suffix = uuid4().hex[:10]
    app_db = PostgresDb(id="postgres", db_engine=engine, db_schema=f"app_{suffix}")
    docs_db = PostgresDb(id="postgres", db_engine=engine, db_schema=f"docs_{suffix}")
    api_db = PostgresDb(id="postgres", db_engine=engine, db_schema=f"api_{suffix}")
    _create_pre_v3_catalog(docs_db)
    _create_pre_v3_catalog(api_db)
    docs = DocsKnowledge(name="Docs", db=docs_db, url="https://docs.example.org", embedder=RecordingEmbedder())
    api = DocsKnowledge(name="API", db=api_db, url="https://api.example.org", embedder=RecordingEmbedder())

    with TestClient(AgentOS(db=app_db, knowledge=[docs, api], telemetry=False).get_app()) as client:
        assert client.post(f"/databases/{target}/migrate").status_code == 200
        assert not docs.list_pages().pages
        assert not api.list_pages().pages


@pytest.mark.parametrize("registration", ["shared", "agent", "explicit", "separate", "registry"])
def test_agentos_can_migrate_an_old_knowledge_catalog(docs_site, registration):
    from fastapi.testclient import TestClient

    from agno.agent import Agent
    from agno.exceptions import MigrationRequiredError
    from agno.os import AgentOS
    from agno.registry import Registry

    docs, _ = docs_site
    db = docs.db
    _create_pre_v3_catalog(db)

    if registration == "shared":
        server = AgentOS(db=db, agents=[Agent(knowledge=docs)], telemetry=False)
    elif registration == "agent":
        server = AgentOS(agents=[Agent(knowledge=docs)], telemetry=False)
    elif registration == "separate":
        app_db = PostgresDb(db_engine=db.db_engine, db_schema="app_" + uuid4().hex[:10])
        server = AgentOS(db=app_db, knowledge=[docs], telemetry=False)
    elif registration == "registry":
        server = AgentOS(agents=[Agent(id="reader")], registry=Registry(knowledge=[docs]), telemetry=False)
    else:
        server = AgentOS(knowledge=[docs], telemetry=False)
    app = server.get_app()
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        with pytest.raises(MigrationRequiredError):
            docs.list_pages()
        assert client.post("/databases/all/migrate").status_code == 200
        assert not docs.list_pages().pages
        assert not docs.vector_db.embedder.calls


@pytest.mark.parametrize("version,column", [("3.3.0", "user_id"), ("2.5.6", "description")])
def test_agentos_rejects_catalog_that_pending_migrations_cannot_repair(docs_site, version, column):
    from fastapi.testclient import TestClient

    from agno.exceptions import MigrationRequiredError
    from agno.os import AgentOS

    docs, _ = docs_site
    db = docs.db
    db._create_all_tables()
    with db.db_engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {db.db_schema}.{db.knowledge_table_name} DROP COLUMN {column}"))
    db.upsert_schema_version(db.knowledge_table_name, version)

    app = AgentOS(knowledge=[docs], telemetry=False).get_app()
    with pytest.raises(MigrationRequiredError, match=db.knowledge_table_name), TestClient(app):
        pytest.fail("started with a catalog that cannot be migrated")


def test_agentos_reuses_custom_setup_but_revalidates_on_restart(docs_site, monkeypatch):
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock

    from fastapi.testclient import TestClient

    from agno.fs.errors import SchemaOutdatedError
    from agno.os import AgentOS

    docs, _ = docs_site
    setup = AsyncMock(wraps=docs.asetup)
    monkeypatch.setattr(docs, "asetup", setup)

    @asynccontextmanager
    async def prepare_docs(app):
        await docs.asetup()
        yield

    with TestClient(AgentOS(knowledge=[docs], lifespan=prepare_docs, telemetry=False).get_app()):
        setup.assert_awaited_once_with()

    # Reusing a previously prepared instance must not mask a broken deployment.
    table = docs.page_store.backend.table.fullname
    with docs.db.db_engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} DROP COLUMN size_bytes"))
    with (
        pytest.raises(SchemaOutdatedError, match="size_bytes"),
        TestClient(AgentOS(knowledge=[docs], telemetry=False).get_app()),
    ):
        pytest.fail("served an incompatible page schema")
    assert setup.await_count == 2
    assert docs._page_engine.pool.checkedin() == 0


@pytest.mark.parametrize("drop_table", [False, True])
@pytest.mark.parametrize("standalone", [False, True])
def test_agentos_rechecks_prepared_catalog_at_startup(docs_site, drop_table, standalone):
    from fastapi.testclient import TestClient

    from agno.exceptions import SchemaMismatchError
    from agno.os import AgentOS

    docs, _ = docs_site
    app = AgentOS(knowledge=[docs], telemetry=False).get_app()
    if standalone:
        docs.setup()
    else:
        with TestClient(app) as client:
            assert client.get("/knowledge/content").status_code == 200

    table = docs._page_catalog.fullname
    with docs.db.db_engine.begin() as conn:
        conn.execute(text(f"DROP TABLE {table}" if drop_table else f"ALTER TABLE {table} DROP COLUMN description"))
    if drop_table:
        with TestClient(app) as client:
            assert client.get("/knowledge/content").status_code == 200
    else:
        with pytest.raises(SchemaMismatchError, match=docs.db.knowledge_table_name), TestClient(app):
            pytest.fail("served an incompatible knowledge catalog")


def test_docs_knowledge_agentos(docs_site):
    from fastapi.testclient import TestClient

    from agno.agent import Agent
    from agno.knowledge import DocsKnowledge
    from agno.os import AgentOS
    from agno.registry import Registry

    writer, _ = docs_site
    writer.refresh()
    docs = DocsKnowledge(db=writer.content_db, url=writer.url, embedder=RecordingEmbedder())
    agent = Agent(name="Reader", search_knowledge=False, telemetry=False)
    os = AgentOS(
        db=docs.content_db, agents=[agent], knowledge=[docs], registry=Registry(knowledge=[docs]), telemetry=False
    )
    client = TestClient(os.get_app())
    assert agent.knowledge is None and not agent.search_knowledge
    assert client.get("/knowledge/config").status_code == 200
    assert client.get("/knowledge/content").json()["meta"]["total_count"] == 3
    result = client.post("/knowledge/search", json={"query": "Agent"})
    assert result.status_code == 200
    assert result.json()["data"][0]["meta_data"]["url"] == "https://public.example.org/docs/agent"


def test_docs_knowledge_loopback_site(engine):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    from agno.knowledge import DocsKnowledge

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            body = {"/docs/llms.txt": b"- [Agent](agent.md)", "/docs/agent.md": b"# Agent\n\nA local agent."}[self.path]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            docs = DocsKnowledge(
                db=PostgresDb(db_engine=engine),
                url=f"http://localhost:{server.server_port}/docs",
                public_url="http://localhost:3000/docs",
                embedder=RecordingEmbedder(),
            )
            assert docs.refresh().updated == 1
            assert docs.search_pages("agent").results[0].url == "http://localhost:3000/docs/agent"
            assert docs.read_page("/agent").url == "http://localhost:3000/docs/agent"
        finally:
            server.shutdown()
            worker.join()


def test_docs_knowledge_dimension_mismatch_fails_before_embedding(docs_site):
    from agno.knowledge import DocsKnowledge

    docs, _ = docs_site
    docs.refresh()
    replacement = RecordingEmbedder()
    replacement.dimensions = 5
    other = DocsKnowledge(db=docs.content_db, url=docs.url, embedder=replacement)
    with pytest.raises(ValueError, match="Restore the original embedder"):
        other.refresh()
    assert not replacement.calls


@pytest.mark.asyncio
async def test_docs_knowledge_first_catalog_reads_during_refreshes(docs_site):
    import asyncio
    import threading

    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from agno.knowledge import DocsKnowledge
    from agno.os.routers.knowledge import get_knowledge_router
    from agno.os.utils import _generate_knowledge_id

    docs, _ = docs_site
    db = docs.content_db

    def collection(name):
        return DocsKnowledge(db=db, url=docs.url, id=name, embedder=RecordingEmbedder())

    writers = [collection(name) for name in ("one", "two", "three")]
    for writer in writers:
        assert writer.refresh().updated == 2
    readers = [collection(writer.id) for writer in writers]
    app = FastAPI()
    app.include_router(get_knowledge_router(readers))
    started = threading.Barrier(3)
    release = threading.Event()

    def pause_refresh(discovered, published):
        started.wait(timeout=10)
        assert release.wait(15)

    refreshes = [asyncio.create_task(writer.arefresh(validate_discovery=pause_refresh)) for writer in writers[:2]]
    try:
        await asyncio.to_thread(started.wait, 10)
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
        ) as client:
            ids = [_generate_knowledge_id(reader.name, db.id, db.knowledge_table_name) for reader in readers]
            responses = await asyncio.gather(
                *(client.get("/knowledge/content", params={"knowledge_id": key}) for key in ids)
            )
            assert [r.status_code for r in responses] == [200, 200, 200]
            assert all(r.json()["meta"]["total_count"] == 3 for r in responses)
        await writers[2].asetup()
        assert len((await writers[2].alist_pages()).pages) == 2
    finally:
        release.set()
        await asyncio.gather(*refreshes)


@pytest.mark.asyncio
async def test_docs_knowledge_concurrent_first_reads_share_setup(docs_site, monkeypatch):
    import asyncio
    import threading

    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from agno.knowledge import DocsKnowledge
    from agno.knowledge.page._coordinator import PageCoordinator
    from agno.os.routers.knowledge import get_knowledge_router

    writer, _ = docs_site
    writer.refresh()
    docs = DocsKnowledge(db=writer.content_db, url=writer.url, embedder=RecordingEmbedder())
    app = FastAPI()
    app.include_router(get_knowledge_router([docs]))
    started, release = threading.Event(), threading.Event()
    calls = []
    setup = PageCoordinator.setup

    def delayed(self, *, budget=None):
        calls.append(self.namespace)
        started.set()
        assert release.wait(10)
        setup(self, budget=budget)

    monkeypatch.setattr(PageCoordinator, "setup", delayed)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        first = asyncio.create_task(docs.alist_pages())
        try:
            assert await asyncio.to_thread(started.wait, 5)
            requests = [asyncio.create_task(client.get("/knowledge/content")) for _ in range(3)]
            sync = asyncio.create_task(asyncio.to_thread(docs.list_pages))
            cancelled = asyncio.create_task(docs.aread_page("/agent"))
            await asyncio.sleep(0)
            cancelled.cancel()
            with pytest.raises(asyncio.CancelledError):
                await cancelled
        finally:
            release.set()
        responses = await asyncio.gather(*requests)
        assert [r.status_code for r in responses] == [200, 200, 200]
        assert all(r.json()["meta"]["total_count"] == 3 for r in responses)
        assert await first == await sync
        assert calls == [docs.page_store.namespace]


@pytest.mark.asyncio
async def test_docs_knowledge_setup_retry_and_read_deadline(docs_site, monkeypatch):
    import asyncio
    import time

    from agno.knowledge.page._coordinator import PageCoordinator

    docs, _ = docs_site
    setup = PageCoordinator.setup
    attempts = []

    def slow_setup(self, *, budget=None):
        attempts.append(1)
        if len(attempts) == 1:
            raise ValueError("transient setup failure")
        time.sleep(2.1)
        setup(self, budget=budget)

    monkeypatch.setattr(PageCoordinator, "setup", slow_setup)
    with pytest.raises(ValueError, match="transient setup failure"):
        await docs.alist_pages()
    results = await asyncio.gather(*(docs.alist_pages() for _ in range(8)))
    assert all(not result.pages for result in results)
    assert len(attempts) == 2


@pytest.mark.parametrize("initially_empty", [True, False])
def test_docs_knowledge_running_reader_rechecks_binding(docs_site, initially_empty):
    from agno.knowledge import DocsKnowledge
    from agno.knowledge.page import SearchUnavailable

    reader, site = docs_site
    if initially_empty:
        assert not reader.list_pages().pages
    else:
        reader.refresh()
        assert "Use Agent" in reader.read_full_page("/agent")
    other = DocsKnowledge(
        db=reader.content_db, url="https://new.example.org/guide", id=reader.id, embedder=RecordingEmbedder()
    )
    if not initially_empty:
        reader.migrate_page_source(expected_source=reader.index_url, target_source=other.index_url, dry_run=False)
    site[other.index_url] = "- [Agent](agent.md)"
    site[other.url + "/agent.md"] = "# New site\n\nDifferent agent.\n"
    other.refresh()
    ident = other.list_pages().pages[0].content_id
    assert "Different agent" in other.read_full_page("/agent")
    with pytest.raises((ValueError, SearchUnavailable)):
        reader.search_pages("Agent")
    for read in (
        reader.list_pages,
        lambda: reader.read_page("/agent"),
        reader.get_content,
        lambda: reader.get_content_by_id(ident),
        lambda: reader.get_content_status(ident),
        reader.setup,
        lambda: reader.read_full_page("/agent"),
    ):
        with pytest.raises(ValueError, match="another documentation source"):
            read()
    assert not reader._page_ready


def test_docs_knowledge_prunes_obsolete_unpublished_failures_only_after_complete_refresh(docs_site):
    from agno.knowledge import DocsKnowledge

    docs, site = docs_site
    other = DocsKnowledge(db=docs.content_db, id="other", url=docs.url, embedder=RecordingEmbedder())
    healthy = site[docs.index_url]
    site[docs.index_url] += "\n- [Missing](missing.md)"
    assert docs.refresh().failed == other.refresh().failed == 1
    missing = next(row for row in docs.get_content()[0] if row.name == "Missing")
    site[docs.index_url] = healthy + "\n- [Broken](#)"
    assert docs.refresh().status == "partial"
    assert docs.get_content_by_id(missing.id) is not None
    site[docs.index_url] = healthy
    assert not docs.refresh().errors
    assert docs.get_content_by_id(missing.id) is None
    assert docs.get_content()[1] == 3 and other.get_content()[1] == 4
    assert len(docs.list_pages().pages) == 2


@pytest.mark.parametrize(
    "line",
    [
        "-  [Tools](tools.md",
        "-[Tools](tools.md)",
        "- [Tools](   )",
        "- [Tools]()",
        "- [Tools](#)",
        "- Tools](tools.md)",
        "- Tools](tools.md): See also [Agent](agent.md).",
        "- ",
        "1. [Tools](tools.md)",
        "[Tools](tools.md)",
        "- https://example.org/guide/tools.md",
        "- <https://example.org/guide/tools.md>",
        "- https://example.org/guide/tools.md: Tools",
        "- <https://example.org/guide/tools.md> Tools",
        "- https://example.org/guide/tools.md - Tools",
        "- **https://example.org/guide/tools.md**: Tools",
        "- `https://example.org/guide/tools.md`: Tools",
    ],
)
def test_docs_knowledge_malformed_discovery_preserves_published_pages(docs_site, line):
    docs, site = docs_site
    assert docs.refresh().updated == 2
    before = docs.list_pages()
    site[docs.index_url] = "- [Agent](agent.md)\n" + line
    report = docs.refresh()
    assert report.status == "partial" and "incomplete_discovery" in report.errors
    assert report.deleted == 0 and docs.list_pages() == before


@pytest.mark.parametrize(
    "prose",
    [
        "- For tutorials, use [Docker Learn](https://docs.docker.com/learn/).",
        "## Root URL\nConsole (requires login)\n\nhttps://console.example.com",
    ],
)
def test_docs_knowledge_prose_links_do_not_prevent_pruning(docs_site, prose):
    docs, site = docs_site
    assert docs.refresh().updated == 2
    site[docs.index_url] = prose + "\n\n## Guides\n- [Agent](agent.md)"
    report = docs.refresh()
    assert report.status == "completed" and report.deleted == 1
    assert [page.path for page in docs.list_pages().pages] == ["/agent.md"]


def test_docs_knowledge_incomplete_filesystem_schema_fails_on_setup(docs_site):
    from agno.fs.errors import SchemaOutdatedError

    docs, _ = docs_site
    docs.setup()
    table = docs.page_store.backend.table.fullname
    with docs.content_db.db_engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} DROP COLUMN size_bytes"))
    with pytest.raises(SchemaOutdatedError, match="missing columns.*size_bytes"):
        docs.setup()


def _pooler_engine(engine, mode, **kwargs):
    from agno.db.postgres import create_postgres_engine

    variable = "AGNO_PAGE_TEST_" + mode.upper() + "_URL"
    if not os.getenv(variable):
        pytest.skip(f"set {variable} to a local PgBouncer wildcard endpoint")
    url = make_url(os.environ[variable])
    assert url.host in ("localhost", "127.0.0.1", "::1")
    return create_postgres_engine(url.set(database=engine.url.database), pooler_mode=mode, **kwargs)


def test_transaction_pool_for_application_and_direct_refresh(engine, docs_site):
    from agno.knowledge import DocsKnowledge

    docs, _ = docs_site
    pooled = _pooler_engine(engine, "transaction")
    try:
        app_db = PostgresDb(db_engine=pooled)
        with app_db.Session() as session:
            assert session.scalar(text("SELECT current_database()")) == engine.url.database
        with pytest.raises(ValueError, match="direct or session-pooled"):
            DocsKnowledge(db=app_db, url=docs.url, embedder=RecordingEmbedder())
        assert docs.refresh().updated == 2
        with pooled.connect() as conn:
            assert (
                conn.execute(text(f'SELECT count(*) FROM "{docs.content_db.db_schema}".agno_docs_files')).scalar_one()
                == 2
            )
    finally:
        pooled.dispose()


@pytest.mark.parametrize("session_pool", [False, True])
async def test_refresh_cancellation_releases_namespace_across_engines(engine, docs_site, session_pool):
    import asyncio
    from threading import Event

    from agno.db.postgres import create_postgres_engine
    from agno.knowledge import DocsKnowledge
    from agno.knowledge.page import PageSourceBusy

    docs, _ = docs_site
    assert docs.refresh().updated == 2
    endpoint = _pooler_engine(engine, "session") if session_pool else create_postgres_engine(engine.url)
    writer = DocsKnowledge(
        db=PostgresDb(db_engine=endpoint, db_schema=docs.content_db.db_schema),
        url=docs.url,
        public_url=docs.public_url,
        embedder=RecordingEmbedder(),
    )
    entered, release = Event(), Event()

    def pause(discovered, published):
        entered.set()
        assert release.wait(10)

    try:
        await writer.asetup()
        with writer._page_engine.connect() as conn:
            assert conn.exec_driver_sql("SHOW statement_timeout").scalar_one() == "30s"
        task = asyncio.create_task(writer.arefresh(validate_discovery=pause))
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            with pytest.raises(PageSourceBusy):
                docs.migrate_page_source(
                    expected_source=docs.index_url,
                    target_source="https://new.example.org/guide/llms.txt",
                    dry_run=False,
                )
            other = DocsKnowledge(db=docs.content_db, id="other", url=docs.url, embedder=RecordingEmbedder())
            assert other.refresh().updated == 2
        finally:
            task.cancel()
            try:
                with pytest.raises(asyncio.CancelledError):
                    await task
            finally:
                release.set()
        for _ in range(100):
            if not _advisory_locks(docs._pages()):
                break
            await asyncio.sleep(0.02)
        assert _advisory_locks(docs._pages()) == 0
        assert (await docs.arefresh()).status == "unchanged"
        assert writer.refresh().status == "unchanged"
    finally:
        if hasattr(writer, "_page_engine"):
            writer._page_engine.dispose()
        endpoint.dispose()


def test_lost_lock_reply_discards_locked_session(docs_site):
    from sqlalchemy import event

    from agno.knowledge.page import SyncFailed

    docs, _ = docs_site
    docs.setup()

    def lose_reply(conn, cursor, statement, parameters, context, many):
        if "pg_try_advisory_lock(" in statement:
            raise RuntimeError("lost lock reply")

    event.listen(docs._page_engine, "after_cursor_execute", lose_reply)
    try:
        with pytest.raises(SyncFailed):
            docs.refresh()
    finally:
        event.remove(docs._page_engine, "after_cursor_execute", lose_reply)
    assert _advisory_locks(docs._pages()) == 0
    assert docs.refresh().updated == 2


@pytest.mark.asyncio
async def test_compact_context_retains_sections_across_republication(docs_site, monkeypatch):
    from agno.knowledge import SearchResultFormat

    docs, site = docs_site
    assert docs.refresh().updated == 2
    docs.search_result_format = SearchResultFormat(score_field="confidence", score_precision=3)
    context = docs.context(expand_pages=True)
    search = docs.search_tool()
    saved = (await search.ainvoke(query=" Agent  ", alternatives=["agent"])).structured_content
    hit = saved["results"][0]
    assert hit["url"] == "https://public.example.org/docs/agent" and hit["path"] == "/agent"
    assert docs.vector_db.embedder.calls[2:] == ["Agent"]
    assert context.expand(saved).pages[0].body == site[docs.url + "/agent.md"]
    site[docs.url + "/agent.md"] = "# Agent\n\nNewer version.\n"
    assert (await docs.arefresh()).updated == 1

    def unexpected_fetch(*args, **kwargs):
        pytest.fail("reading the published index must not fetch the site")

    monkeypatch.setattr(PageSource, "fetch", unexpected_fetch)
    for evidence in (context.expand(saved), await context.aexpand(saved)):
        first = evidence.pages[0]
        assert first.unavailable and first.coverage == "excerpts" and first.revision == hit["revision"]
        assert hit["content"] in first.body and "Newer version" not in evidence.render()
        assert evidence.pages[1].coverage == "full"
    fresh = search.invoke(query="Agent").structured_content
    assert fresh["results"][0]["revision"] != hit["revision"]
    assert "Newer version" in (await context.aexpand(fresh)).pages[0].body
    before = len(docs.vector_db.embedder.calls)
    for args in (
        {"query": "x" * 501},
        {"query": "x", "alternatives": ["a"] * 4},
        {"query": "x", "alternatives": [" "]},
    ):
        with pytest.raises(ValueError):
            docs.search_pages(**args)
        with pytest.raises(ValueError):
            await docs.asearch_pages(**args)
    assert len(docs.vector_db.embedder.calls) == before


def test_docs_named_storage_reopens_explicit_index(docs_site):
    from agno.fs.db import DbFileSystem
    from agno.knowledge import DocsKnowledge
    from agno.vectordb.pgvector import HNSW, SearchType

    template, site = docs_site
    db = template.content_db
    options = dict(db=db, url=template.url, public_url=template.public_url, id="manual", index_version="1")
    original = DocsKnowledge(
        **options,
        page_store=FileSystem(
            DbFileSystem(db=db, table_name="manual_files", db_schema=db.db_schema),
            namespace="manual",
            max_file_bytes=4 * 1024**2,
            max_namespace_bytes=256 * 1024**2,
        ),
        vector_db=PgVector(
            db=db,
            schema=db.db_schema,
            table_name="manual_vectors",
            search_type=SearchType.hybrid,
            vector_index=HNSW(ef_search=200),
            embedder=RecordingEmbedder(),
        ),
    )
    assert original.refresh().updated == 2
    before, binding = original.list_pages(), original.inspect_page_source()
    tables = dict(files_table="manual_files", vectors_table="manual_vectors")
    embedder = RecordingEmbedder()
    reopened = DocsKnowledge(**options, **tables, namespace="manual", embedder=embedder)
    assert reopened._pages().lock_key == original._pages().lock_key
    assert reopened.inspect_page_source() == binding and reopened.list_pages() == before
    page = before.pages[0]
    assert reopened.read_full_page(page.path, revision=page.revision) == site[template.url + page.path]
    assert not embedder.calls
    assert reopened.search_pages("Agent").results
    calls = list(embedder.calls)
    assert reopened.refresh().status == "unchanged"
    assert embedder.calls == calls and reopened.list_pages() == before
    assert reopened.inspect_page_source() == binding

    neighbor = DocsKnowledge(**options, **tables, namespace="other", embedder=RecordingEmbedder())
    assert neighbor._pages().lock_key != reopened._pages().lock_key
    assert not neighbor.list_pages().pages and not neighbor.search_pages("Agent").results
    site[template.url + page.path] += "\nNew section.\n"
    assert reopened.refresh().updated == 1
    assert "New section." in original.read_full_page(page.path)
    assert not neighbor.list_pages().pages


def test_targeted_first_refresh_claims_catalog_without_a_full_sync(docs_site):
    from agno.knowledge import DocsKnowledge

    template, _ = docs_site
    options = dict(db=template.content_db, id="manual", url=template.url, embedder=RecordingEmbedder())
    first = DocsKnowledge(**options, files_table="first_files")
    other = DocsKnowledge(**options, files_table="other_files")
    other.setup()
    assert first.refresh(paths=["/agent.md"]).updated == 1
    with pytest.raises(ValueError, match="another filesystem"):
        other.refresh()
    status = first.get_status()
    assert status.last_sync is status.sync_status is status.last_refreshed_at is None
    assert first.refresh().updated == 1


def test_targeted_website_refresh_skips_removal_probes(website_site, monkeypatch):
    from agno.knowledge.page._website_source import WebsitePageSource

    website, _ = website_site
    assert website.refresh().updated == 3
    monkeypatch.setattr(WebsitePageSource, "_verify_removals", lambda *_: pytest.fail("unexpected removal probe"))
    assert website.refresh(paths=["/pricing.md"]).deleted == 0


@pytest.mark.parametrize("separate_vectors", [False, True])
def test_docs_catalog_rejects_same_namespace_in_other_files_table(docs_site, separate_vectors):
    from agno.knowledge import DocsKnowledge

    template, site = docs_site
    options = dict(db=template.content_db, id="manual", embedder=RecordingEmbedder())
    first = DocsKnowledge(**options, url=template.url, files_table="first_files")
    second_url = "https://other.example.org"
    site[second_url + "/llms.txt"] = "- [Other](agent.md)"
    site[second_url + "/agent.md"] = "# Other\\n\\nOther corpus.\\n"
    other = dict(url=second_url, files_table="other_files", vectors_table="other_vectors" if separate_vectors else None)
    # An instance that started before either publisher must also fail closed.
    early = DocsKnowledge(**options, **other)
    early.setup()
    assert first.refresh().updated == 2
    with pytest.raises(ValueError, match="another filesystem"):
        DocsKnowledge(**options, **other).setup()
    with pytest.raises(ValueError, match="another filesystem"):
        early.refresh()
    with pytest.raises(ValueError, match="another filesystem"):
        early.list_pages()
    assert len(first.list_pages().pages) == 2
    assert first.read_page("/agent").url == template.url + "/agent"
    assert all(hit.url.startswith(template.url) for hit in first.search_pages("Agent").results)
    assert first.refresh().status == "unchanged"


def test_docs_concurrent_first_refresh_claims_catalog_once(docs_site):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from agno.knowledge import DocsKnowledge

    template, _ = docs_site
    barrier = Barrier(2)

    def publish(table):
        docs = DocsKnowledge(db=template.content_db, url=template.url, files_table=table, embedder=RecordingEmbedder())
        docs.setup()
        barrier.wait(timeout=5)
        try:
            report = docs.refresh()
        except ValueError as exc:
            assert "another filesystem" in str(exc)
            assert not docs.vector_db.embedder.calls
            return False
        assert report.updated == 2 and len(docs.list_pages().pages) == 2
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(publish, ("first_files", "other_files"))) == [False, True]


@pytest.mark.asyncio
async def test_shared_page_tools_and_registered_eval_use_published_revision(docs_site):
    from agno.eval import SearchCase, SearchEval
    from agno.knowledge import SearchResultFormat

    docs, site = docs_site
    search = docs.search_tool(search_result_format=SearchResultFormat(score_field="confidence", score_precision=3))
    files = docs.filesystem.tool(empty_index_message="No pages")
    empty = await files.ainvoke(command="ls /")
    assert empty.is_error and empty.content == "No pages"
    assert docs.refresh().updated == 2
    hit = search.invoke(query="Agent").structured_content["results"][0]
    assert hit["path"] == "/agent" and "confidence" in hit
    assert "Use Agent" in files.invoke(command="cat /agent").content
    calls = len(docs.vector_db.embedder.calls)
    report = await SearchEval(
        search=search, cases=[SearchCase("Agent", ["/agent"])], corpus=docs, match_on="path"
    ).arun()
    assert report.corpus_revision and report.results[0].first_rank == 1
    assert docs.vector_db.embedder.calls[calls:] == ["Agent"]
    sample = await SearchEval(
        search=search,
        corpus=docs,
        match_on="path",
        cases=[SearchCase("Agent", "/agent", tags=["guide"]), SearchCase("skip", "/missing", tags=["other"])],
    ).arun(tag="guide")
    assert sample.status == "PASS" and sample.sampled and sample.results[0].first_rank == 1
    assert set(sample.by_tag) == {"guide"} and sample.measurements[0].count == 1
    assert docs.vector_db.embedder.calls[calls:] == ["Agent", "Agent"]

    site[docs.url + "/agent.md"] = "# Agent\n\nUpdated Agent guide.\n"
    assert (await docs.arefresh()).updated == 1
    updated = await search.ainvoke(query="Agent")
    assert updated.structured_content["results"][0]["revision"] != hit["revision"]
    assert "Updated Agent" in (await files.ainvoke(command="cat /agent")).content


@pytest.mark.parametrize("session_pool", [False, True])
@pytest.mark.parametrize("options", [{"isolation_level": "AUTOCOMMIT"}, {"connect_args": {"autocommit": True}}])
async def test_autocommit_application_keeps_page_publication_atomic(
    engine, docs_site, monkeypatch, session_pool, options
):
    from agno.db.postgres import create_postgres_engine
    from agno.knowledge import DocsKnowledge

    reader, site = docs_site
    assert reader.refresh().updated == 2
    before = reader.read_page("/agent")
    endpoint = (
        _pooler_engine(engine, "session", **options) if session_pool else create_postgres_engine(engine.url, **options)
    )
    writer = DocsKnowledge(
        db=PostgresDb(db_engine=endpoint, db_schema=reader.content_db.db_schema),
        url=reader.url,
        public_url=reader.public_url,
        embedder=RecordingEmbedder(),
    )
    site[reader.url + "/agent.md"] += "\nChanged content.\n"
    replace = writer.vector_db._replace_page_on

    def fail_after_vectors(conn, content_id, records):
        replace(conn, content_id, records)
        raise RuntimeError("injected failure after writing vectors")

    try:
        with monkeypatch.context() as patch:
            patch.setattr(writer.vector_db, "_replace_page_on", fail_after_vectors)
            report = await writer.arefresh()
        assert report.failed_paths == ("/agent.md",)
        assert reader.read_page("/agent") == before
        assert writer.refresh().updated == 1
        assert "Changed content." in reader.read_page("/agent").text
        with endpoint.connect() as conn:
            assert conn.connection.driver_connection.autocommit is True
    finally:
        if hasattr(writer, "_page_engine"):
            writer._page_engine.dispose()
        endpoint.dispose()


def test_docs_shared_url_database_and_studio_restart(engine, docs_site):
    import json
    from unittest.mock import patch

    from sqlalchemy import event

    from agno.agent import Agent
    from agno.knowledge import DocsKnowledge
    from agno.models.openai import OpenAIResponses
    from agno.os import AgentOS
    from agno.registry import Registry
    from agno.tools.studio import StudioTools

    original, _ = docs_site
    schema = "app_" + uuid4().hex[:10]
    url = engine.url.set(drivername="postgres").update_query_dict(
        {"connect_timeout": "9", "application_name": "manuals"}
    )
    db = PostgresDb(id="app", db_url=url.render_as_string(hide_password=False), db_schema=schema)
    seen = []

    @event.listens_for(db.db_engine, "do_connect")
    def credentials(dialect, record, args, params):
        seen.append(params["connect_timeout"])
        params["password"] = engine.url.password

    docs = DocsKnowledge(db=db, url=original.url, embedder=RecordingEmbedder())
    registry = Registry(models=[OpenAIResponses(id="gpt-5.6-luna")])
    studio = StudioTools(registry=registry)
    # Check the database passed to tracing without instrumenting workflows in later tests.
    with patch("agno.os.app.setup_tracing_for_os") as setup_tracing:
        agent_os = AgentOS(db=db, registry=registry, knowledge=[docs], tracing=True, telemetry=False)
    setup_tracing.assert_called_once_with(db=db)
    assert agent_os.db is docs.content_db is registry.get_db("app") is db
    assert docs.page_store.backend.db_engine is docs.vector_db.db_engine is db.db_engine
    try:
        assert docs.refresh().updated == 2
        assert docs.refresh().status == "unchanged"
        pages = docs._pages()
        assert pages.engine.pool is not db.db_engine.pool
        assert _advisory_locks(pages) == 0
        with pages.engine.connect() as conn:
            assert conn.scalar(text("SHOW application_name")) == "manuals"
        result = json.loads(
            studio.create_agent(name="Manual", component_id="manual", instructions="Help.", publish=True)
        )
        assert result["ok"], result
        stored = db.get_config("manual")["config"]
        assert stored["db"]["id"] == "app" and "db_url" not in stored["db"]
        assert len(seen) >= 2 and set(seen) == {"9"}
        restarted = PostgresDb(id="app", db_url=engine.url, db_schema=schema)
        try:
            assert Agent.load("manual", db=restarted, strict=True).db is restarted
        finally:
            restarted.db_engine.dispose()
    finally:
        docs._pages().engine.dispose()
        db.db_engine.dispose()


@pytest.fixture
def website_site(engine, monkeypatch):
    import httpx

    from agno.knowledge import WebsiteKnowledge
    from agno.knowledge.reader.utils import public_fetch

    monkeypatch.setattr(PageSource, "retry_base_seconds", 0)
    db = PostgresDb(db_engine=engine, db_schema="website_" + uuid4().hex[:10])
    url = "https://www.example.org"
    site = {
        "/": "<main>Home</main>",
        "/llms.txt": "- [Start](/start.md)\n- [Prices](/pricing.md)",
        "/sitemap.xml": "<urlset><url><loc>/pricing</loc></url></urlset>",
        "/pricing.md": "# Pricing\n\nThe service costs five credits.",
        "/start.md": "# Setup\n\nInstallation instructions.",
    }

    async def fetch(target, max_bytes, **kwargs):
        assert target.startswith(url + "/")
        path = target[len(url) :]
        body = site.get(path, 404)
        if isinstance(body, tuple):
            status, location = body
            if status == 200:
                return target, b"<rss/>", location
            destination = url + location if location.startswith("/") else None
            raise public_fetch.PublicRedirectError("Moved", target=destination, permanent=status in (301, 308))
        if isinstance(body, int):
            httpx.Response(body, request=httpx.Request("GET", target)).raise_for_status()
        return target, body.encode(), "text/html" if path == "/" else "text/plain"

    monkeypatch.setattr(public_fetch, "_fetch", fetch)
    return WebsiteKnowledge(db=db, url=url, embedder=RecordingEmbedder()), site


@pytest.mark.asyncio
async def test_website_refresh_search_context_and_read(website_site):
    import json

    from agno.eval import SearchCase, SearchEval
    from agno.run.agent import RunInput

    website, site = website_site
    website.setup()
    await website.asetup()
    counts = []
    report = await website.arefresh(validate_discovery=lambda n, old: counts.append((n, old)))
    assert report.updated == 3 and counts == [(3, 0)]
    calls = website.vector_db.embedder.calls
    assert len(calls) == 3
    assert website.refresh().status == "unchanged" and len(calls) == 3
    assert list(website.stream_refresh(reindex=True))[-1].updated == 3 and len(calls) == 6
    assert [event async for event in website.astream_refresh()][-1].status == "unchanged"
    assert len(calls) == 6

    search = website.search_tool(name="search_website")
    read = await website.aread_tool()
    query = "Installation"
    hit = search.invoke(query=query).structured_content["results"][0]
    assert hit["path"] == "/start.md" and hit["url"] == website.url + "/start.md"
    assert hit == (await search.ainvoke(query=query)).structured_content["results"][0]
    args = dict(path=hit["path"], revision=hit["revision"])
    first = read.invoke(**args, max_chars=5).structured_content
    rest = (await read.ainvoke(**args, offset=first["next_offset"])).structured_content
    assert first["path"] == rest["path"] == "/start.md"
    assert first["text"] + rest["text"] == site["/start.md"]
    assert rest["next_offset"] is None
    assert website.read_page("/pricing").url == website.url + "/pricing"

    default = website.context()
    excerpts = default(RunInput(input_content=query))
    assert 'path="/start.md" coverage="excerpts"' in excerpts
    assert excerpts == await default.__acall__(RunInput(input_content=query))

    context = website.context(include_previous_query=True, expand_pages=True)
    evidence = context(RunInput(input_content=query))
    assert site["/start.md"] in evidence and 'path="/start.md" coverage="full"' in evidence
    assert evidence == await context.__acall__(RunInput(input_content=query))
    evaluation = await SearchEval(
        search=search, cases=[SearchCase(query, ["/start.md"])], corpus=website, match_on="path"
    ).arun()
    assert evaluation.corpus_revision and evaluation.results[0].first_rank == 1

    before = len(calls)
    site["/start.md"] += " Revised."
    assert website.refresh().updated == 1 and len(calls) == before + 1
    changed = await read.ainvoke(**args)
    assert changed.is_error and json.loads(changed.content)["error"] == "page_changed"
    assert "Revised." in read.invoke(path="/start.md").content


def test_website_failed_partial_truncated_and_deleted(website_site):
    website, site = website_site
    assert website.refresh().updated == 3
    read = website.read_tool()
    original = read.invoke(path="/start.md").structured_content
    site["/llms.txt"] = "- [Start](/start.md)"
    site["/sitemap.xml"] = "<urlset><url><loc>/</loc></url></urlset>"
    site["/start.md"] = 503
    del site["/pricing.md"]
    report = website.refresh()
    assert report.failed == 1 and report.deleted == 0
    assert read.invoke(path="/start.md").structured_content == original
    assert "five credits" in website.read_page("/pricing").text

    site["/start.md"] = original["text"]
    site["/llms.txt"] += "\n- [Missing](/_llms/part.txt)"
    report = website.refresh()
    assert report.status == "partial" and "incomplete_discovery" in report.errors and not report.deleted
    site["/llms.txt"] = "- [Start](/start.md)"
    site["/pricing.md"] = "# Pricing\nStill here"
    assert website.refresh().status == "unchanged"
    assert "five credits" in website.read_page("/pricing").text
    site["/pricing.md"] = 410
    assert website.refresh().deleted == 1
    assert read.invoke(path="/pricing").is_error
    assert website.refresh().status == "unchanged"


def test_website_concurrent_refresh_has_one_writer(website_site):
    from concurrent.futures import ThreadPoolExecutor

    website, _ = website_site
    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = list(pool.map(lambda _: website.refresh(), range(2)))
    assert sorted(report.status for report in reports) == ["completed", "unchanged"]
    assert len(website.vector_db.embedder.calls) == 3


def test_website_preserves_known_pair_and_last_good_revision(website_site):
    website, site = website_site
    assert website.refresh().updated == 3
    original = website.read_page("/pricing")
    site["/pricing"] = "Still available"
    del site["/sitemap.xml"]
    assert website.refresh().status == "unchanged"
    assert len(website.list_pages().pages) == 3
    assert website.read_page("/pricing") == original

    site["/pricing.md"] = "# Heading only"
    assert website.refresh().failed == 1
    assert website.read_page("/pricing") == original

    site["/llms.txt"] = "- [Start](/start.md)"
    site["/pricing.md"] = 404
    site["/pricing"] = "Still available"
    assert website.refresh().status == "unchanged"
    assert website.read_page("/pricing") == original
    site["/pricing"] = 404
    assert website.refresh().deleted == 1


def test_website_keeps_markdown_identity_across_rendered_fallback(website_site):
    website, site = website_site
    assert website.refresh().updated == 3
    site["/pricing.md"] = 404
    site["/pricing"] = "Temporary rendered page."
    assert website.refresh().updated == 1
    del site["/sitemap.xml"]
    site["/pricing.md"] = "# Pricing\n\nRestored page."
    report = website.refresh()
    assert report.status == "completed" and report.updated == 1
    assert len(website.list_pages().pages) == 3
    assert website.read_page("/pricing").text == site["/pricing.md"]


@pytest.mark.parametrize("html_only", [False, True])
def test_website_does_not_prune_restored_markdown_after_fallback(website_site, html_only):
    website, site = website_site
    if html_only:
        assert website.refresh().updated == 3
        site["/llms.txt"] = "- [Start](/start.md)"
    site["/pricing.md"] = 404
    site["/pricing"] = "Temporary rendered page."
    assert website.refresh().updated == (1 if html_only else 3)
    del site["/sitemap.xml"]
    site["/llms.txt"] = "- [Start](/start.md)"
    site["/pricing"] = 404
    site["/pricing.md"] = "# Pricing\n\nRestored page."
    assert website.refresh().deleted == 0
    assert website.read_page("/pricing").text == "Temporary rendered page."


def test_website_aggregate_removal_and_unavailable_export(website_site):
    website, site = website_site
    export = "/llms-full.txt"
    remaining = f"# Support\nURL: {website.url}/support\nContact support."
    site[export] = f"# Old plan\nURL: {website.url}/old\nRetired plan.\n" + remaining
    assert website.refresh().updated == 5
    original = website.read_page("/old")

    # An unavailable export preserves its pages without blocking an independent deletion.
    site[export] = 503
    site["/llms.txt"] = "- [Prices](/pricing.md)"
    del site["/start.md"]
    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1
    assert website.read_page("/old") == original

    # The export is readable again. Verify the omitted page itself before removing it.
    site[export] = remaining
    site["/old"] = "Still live."
    assert website.refresh().status == "unchanged"
    assert website.read_page("/old") == original
    site["/old"] = 404
    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1
    assert website.read_tool().invoke(path="/old").is_error
    assert website.read_page("/support").text == remaining


def test_website_fumadocs_preserves_candidates_and_updates_citations(website_site):
    website, site = website_site
    advertised, derived, rendered = "/llms.mdx/teams/overview", "/teams/overview.md", "/teams/overview"
    link = f"\n- [Teams]({advertised})"
    site["/llms.txt"] += link
    site[derived] = "# Teams\n\nManage team members."
    assert website.refresh().updated == 4
    assert website.read_page(rendered).url == website.url + derived

    del site[derived]
    site[rendered] = "<html><main>Temporary rendered page.</main></html>"
    assert website.refresh().updated == 1
    previous = website.read_page(rendered)
    assert previous.url == website.url + rendered

    site["/llms.txt"] = site["/llms.txt"].removesuffix(link)
    del site[rendered]
    site[derived] = "# Teams\n\nRestored Markdown."
    report = website.refresh()
    assert report.status == "unchanged" and not report.deleted
    assert website.read_page(rendered) == previous

    site["/llms.txt"] += link
    site["/sitemap.md"] = f"- [Teams]({derived})"
    site[advertised] = "# Teams\n\nCollaboration settings."
    assert website.refresh().updated == 1
    assert len(website.list_pages().pages) == 4
    hit = website.search_tool().invoke(query="Collaboration").structured_content["results"][0]
    read = website.read_tool().invoke(path=rendered).structured_content
    assert hit["url"] == read["url"] == website.url + advertised
    assert read["text"] == site[advertised]
    assert website.refresh().status == "unchanged"


@pytest.mark.parametrize("retired", ["Outdated prices.", 403, 404, (301, "/plans")])
def test_website_retired_markdown_cannot_override_an_advertised_page(website_site, retired):
    website, site = website_site
    assert website.refresh().updated == 3

    # The site stopped advertising Markdown but still lists the live pricing page.
    site["/llms.txt"] = "- [Start](/start.md)\n- [Plans](/plans)"
    site["/plans"] = "Subscription plans."
    site["/pricing.md"] = retired
    site["/pricing"] = "Updated prices."
    report = website.refresh()
    assert report.status == "completed" and not report.deleted
    assert website.read_page("/pricing").text == "Updated prices."
    website = type(website)(db=website.db, url=website.url, embedder=RecordingEmbedder())
    assert website.refresh().status == "unchanged"
    assert website.read_page("/pricing").text == "Updated prices."


@pytest.mark.parametrize("rendered", ["Updated prices.", 404])
def test_website_markdown_redirect_checks_the_rendered_page_before_pruning(website_site, rendered):
    website, site = website_site
    assert website.refresh().updated == 3
    site["/llms.txt"] += "\n- [Plans](/plans)"
    site["/plans"] = "Subscription plans."
    site["/pricing.md"] = (301, "/plans")
    site["/pricing"] = rendered
    report = website.refresh()
    assert report.status == "completed"
    if rendered == 404:
        assert report.deleted == 1 and report.skipped == 1
    else:
        assert not report.deleted and website.read_page("/pricing").text == rendered


def test_website_fumadocs_after_advertised_route_disappears(website_site):
    website, site = website_site
    original = site["/llms.txt"]
    site["/llms.txt"] += "\n- [Team](/llms.mdx/team)"
    site["/team"] = "Rendered team page."
    assert website.refresh().updated == 4
    site["/llms.txt"] = original
    site["/sitemap.md"] = "- [Team](/team.md)"
    site["/team"] = "Updated team page."
    report = website.refresh()
    assert report.status == "completed"
    assert website.read_page("/team").text == site["/team"]


def test_website_listed_alias_requires_published_replacement(website_site):
    website, site = website_site
    assert website.refresh().updated == 3
    original = website.read_page("/pricing")
    site["/llms.txt"] = "- [Start](/start.md)\n- [Plans](/plans)"
    del site["/pricing.md"]
    site["/pricing"] = (301, "/plans")
    for failure in (404, (301, "/pricing")):
        site["/plans"] = failure
        report = website.refresh()
        assert report.status == "partial" and not report.deleted
        assert website.read_page("/pricing") == original
    site["/plans"] = "Current subscription plans."
    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1 and report.skipped == 1
    assert website.read_page("/plans").text == site["/plans"]
    assert website.refresh().status == "unchanged"


def test_website_root_redirect_retains_only_that_page(website_site):
    website, site = website_site
    assert website.refresh().updated == 3
    original = website.read_page("/pricing")
    site["/llms.txt"] = 403
    site["/sitemap.xml"] = "<urlset><url><loc>/plans</loc></url></urlset>"
    site["/plans"] = "The new plans."
    site["/pricing"] = (301, "/")
    del site["/pricing.md"], site["/start.md"]
    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1
    assert website.read_page("/pricing") == original
    assert website.read_tool().invoke(path="/start.md").is_error
    assert website.refresh().status == "unchanged"
    site["/pricing"] = 410
    assert website.refresh().deleted == 1


def test_website_citations_follow_live_urls_across_restarts(website_site):
    website, site = website_site
    site["/pricing"] = "Five credits."
    assert website.refresh().updated == 3
    original = website.read_page("/pricing")
    del site["/sitemap.xml"]
    assert website.refresh().status == "unchanged"
    assert website.read_page("/pricing") == original

    # Losing an index does not prove that the public URL is dead. A 404 does.
    site["/pricing"] = 404
    site["/pricing.md"] = "# Pricing\n\nSeven credits."
    assert website.refresh().updated == 1

    def check_restart(expected_url, query):
        restarted = type(website)(db=website.db, url=website.url, embedder=RecordingEmbedder())
        assert restarted.refresh().status == "unchanged"
        hit = restarted.search_tool().invoke(query=query).structured_content["results"][0]
        assert hit["path"] == "/pricing"
        read = restarted.read_tool().invoke(path=hit["path"], revision=hit["revision"]).structured_content
        assert read["url"] == hit["url"] == website.url + expected_url
        assert query in read["text"]

    check_restart("/pricing.md", "Seven")
    site["/llms.txt"] = "- [Start](/start.md)"
    site["/sitemap.xml"] = "<urlset><url><loc>/pricing</loc></url></urlset>"
    site["/pricing"] = "Eleven credits."
    assert website.refresh().updated == 1
    check_restart("/pricing", "Eleven")


def test_website_unconfirmed_removals_do_not_block_confirmed_deletions(website_site):
    website, site = website_site
    site["/llms.txt"] += "\n- [Private](/private)\n- [Moved](/moved)"
    site["/private"] = "Private content."
    site["/moved"] = "Original page."
    assert website.refresh().updated == 5
    site["/llms.txt"] = "- [New](/new)"
    site["/new"] = "New page."
    del site["/sitemap.xml"], site["/start.md"], site["/pricing.md"]
    site["/pricing"] = "Still available."
    site["/private"] = 403
    site["/moved"] = (302, "/login")
    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1
    assert website.read_tool().invoke(path="/start.md").is_error
    assert website.refresh().status == "unchanged"
    assert website.read_page("/private").text == "Private content."
    assert website.read_page("/moved").text == "Original page."
    assert "five credits" in website.read_page("/pricing").text
    site["/private"] = site["/moved"] = site["/pricing"] = 410
    assert website.refresh().deleted == 3


def test_website_skips_only_new_non_pages(website_site):
    website, site = website_site
    assert website.refresh().updated == 3
    site["/llms.txt"] = "- [Prices](/pricing.md)\n- [Login](/login)\n- [Feed](/feed)\n- [Old](/old)"
    del site["/start.md"]
    site["/login"] = '<html><main><form><input type="password"></form></main></html>'
    site["/feed"] = (200, "application/rss+xml")
    site["/old"] = (302, "/")
    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1 and report.skipped == 3
    assert website.refresh().status == "unchanged"
    original = website.read_page("/pricing")
    site["/pricing.md"] = 403
    for failure in (site["/login"], site["/feed"], site["/old"], 503):
        site["/pricing"] = failure
        report = website.refresh()
        assert report.status == "partial" and report.failed == 1
        assert website.read_page("/pricing") == original
    site["/pricing"] = "New rendered price."
    assert website.refresh().updated == 1
    assert website.read_page("/pricing").text == site["/pricing"]


def test_website_navigation_redirects_and_new_markdown_preserve_page_identity(website_site):
    website, site = website_site
    del site["/llms.txt"], site["/sitemap.xml"]
    site["/"] = '<main>Home <a href="/docs">Docs</a><a href="/forum">Forum</a><a href="/team/">Team</a></main>'
    site["/docs"] = (301, "/docs/intro")
    site["/docs/intro"] = "Introduction."
    site["/forum"] = (301, "https://community.example.org/")
    site["/team/"] = "Our team."
    report = website.refresh()
    assert report.status == "completed" and report.updated == 3
    assert website.read_page("/docs/intro").text == "Introduction."
    site["/llms.txt"] = "- [Team](/team.md)\n- [Docs](/docs/intro.md)"
    site["/team.md"] = "# Team\n\nUpdated team."
    site["/docs/intro.md"] = "# Introduction\n\nNew introduction."
    assert website.refresh().status == "completed"
    assert website.refresh().status == "unchanged"
    assert len(website.list_pages().pages) == 3
    assert website.read_page("/team").text == site["/team.md"]
    assert website.read_page("/team").url == website.url + "/team/"


def test_website_new_pair_cannot_prune_a_published_markdown_page_on_sign_in(website_site):
    website, site = website_site
    assert website.refresh().updated == 3
    original = website.read_tool().invoke(path="/start.md").structured_content
    assert "Installation" in original["text"]
    site["/sitemap.xml"] = "<urlset><url><loc>/pricing</loc></url><url><loc>/start</loc></url></urlset>"
    site["/start.md"] = 404
    site["/start"] = '<html><main><form><input type="password"></form></main></html>'
    report = website.refresh()
    assert report.status == "partial" and not report.deleted
    assert website.read_tool().invoke(path="/start.md").structured_content == original


@pytest.mark.asyncio
@pytest.mark.parametrize("listed", [True, False])
async def test_website_rendered_redirect_checks_historical_markdown(website_site, listed):
    website, site = website_site
    assert website.refresh().updated == 3
    site["/llms.txt"] = "- [Start](/start.md)"
    site["/pricing.md"] = 404
    site["/pricing"] = "Updated rendered prices."
    assert website.refresh().updated == 1
    original = website.read_page("/pricing")

    website = type(website)(db=website.db, url=website.url, embedder=RecordingEmbedder())
    assert (await website.arefresh()).status == "unchanged"
    site["/pricing.md"] = "# Pricing\n\nRestored Markdown."
    site["/pricing"] = (301, "/plans")
    site["/plans"] = "Current plans."
    pricing = "<url><loc>/pricing</loc></url>" if listed else ""
    site["/sitemap.xml"] = f"<urlset>{pricing}<url><loc>/plans</loc></url></urlset>"

    report = await website.arefresh()
    assert report.status == "completed" and not report.deleted
    assert website.refresh().status == "unchanged"
    assert website.read_page("/pricing", revision=original.revision) == original
    site["/pricing.md"] = 410
    assert website.refresh().deleted == 1
    assert website.read_tool().invoke(path="/pricing").is_error


@pytest.mark.parametrize(
    "redirect,live,listed",
    [("/pricing.md", "/pricing", False), ("/pricing", "/pricing.md", False), ("/pricing", "/pricing.md", True)],
)
def test_website_retained_page_does_not_require_skipped_replacement(website_site, redirect, live, listed):
    website, site = website_site
    assert website.refresh().updated == 3
    original = website.read_page("/pricing")
    del site["/llms.txt"], site["/start.md"]
    pricing = "<url><loc>/pricing</loc></url>" if listed else ""
    site["/sitemap.xml"] = f"<urlset>{pricing}<url><loc>/plans</loc></url></urlset>"
    site[redirect] = (301, "/plans")
    site[live] = "Still available."
    site["/plans"] = '<html><main><form><input type="password"></form></main></html>'

    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1
    assert set(report.skipped_paths) == ({"/plans.md", "/pricing.md"} if listed else {"/plans.md"})
    assert website.read_tool().invoke(path="/start.md").is_error
    assert website.refresh().status == "unchanged"
    assert website.read_page("/pricing") == original

    # Once the live copy disappears, publication of the replacement is required.
    site[live] = 404
    report = website.refresh()
    assert "unpublished_replacement" in report.errors and not report.deleted
    assert website.read_page("/pricing") == original
    site["/plans"] = "Subscription plans."
    assert website.refresh().deleted == 1


@pytest.mark.parametrize(
    "markdown", [403, '<html><main><form><input type="password"></form></main></html>'], ids=["forbidden", "sign-in"]
)
@pytest.mark.parametrize("skip_replacement", [False, True])
def test_website_unconfirmed_markdown_survives_rendered_redirect(website_site, markdown, skip_replacement):
    website, site = website_site
    assert website.refresh().updated == 3

    site["/pricing.md"] = markdown
    site["/pricing"] = "Updated rendered prices."
    assert website.refresh().updated == 1
    original = website.read_page("/pricing")
    assert original.text == site["/pricing"]

    site["/llms.txt"] = "- [Prices](/pricing.md)"
    del site["/start.md"]
    site["/sitemap.xml"] = "<urlset><url><loc>/pricing</loc></url><url><loc>/plans</loc></url></urlset>"
    site["/pricing"] = (301, "/plans")
    site["/plans"] = (302, "/login") if skip_replacement else "Subscription plans."
    report = website.refresh()
    assert report.status == "completed" and report.deleted == 1
    assert website.read_tool().invoke(path="/start.md").is_error
    assert website.refresh().status == "unchanged"
    assert website.read_page("/pricing", revision=original.revision) == original

    site["/pricing.md"] = 404
    if skip_replacement:
        report = website.refresh()
        assert "unpublished_replacement" in report.errors and not report.deleted
        site["/plans"] = "Subscription plans."
    assert website.refresh().deleted == 1
    assert website.read_tool().invoke(path="/pricing").is_error


@pytest.mark.asyncio
async def test_exact_paths_never_prune_or_overwrite_full_sync_status(corpus):
    knowledge, _, site = corpus
    index = "https://docs.example.com/llms.txt"
    other = "https://docs.example.com/other.md"
    site[index] += f"\n- [Other]({other})"
    site[other] = "# Other\n\nMore details."
    report = knowledge.sync_pages(url=index)
    assert report.indexed == report.updated == 2
    site[index] = site[index].splitlines()[0]
    site["https://docs.example.com/agent.md"] += "Updated."
    with pytest.raises(ValueError, match="missing"):
        await knowledge.async_sync_pages(url=index, paths=["/agent.md", "/other.md"])
    report = await knowledge.async_sync_pages(url=index, paths=["/agent.md"])
    assert report.changed == 1 and report.indexed == report.deleted == 0
    assert {p.path for p in knowledge.list_pages().pages} == {"/agent.md", "/other.md"}
    assert knowledge.get_status().last_sync["indexed"] == 2


def test_managed_status_follows_namespace_across_name_changes(corpus):
    knowledge, _, _ = corpus
    knowledge.sync_pages(url="https://docs.example.com/llms.txt")
    reopened = Knowledge(
        name="Renamed", db=knowledge.db, page_store=knowledge.page_store, vector_db=knowledge.vector_db
    )
    reopened.setup()
    assert len(reopened.list_pages().pages) == 1
    assert reopened.get_status().content_count == 1

    other = Knowledge(
        name=knowledge.name,
        db=knowledge.db,
        page_store=FileSystem(knowledge.db, namespace="other-" + uuid4().hex[:8]),
        vector_db=knowledge.vector_db,
    )
    other.setup()
    assert other.get_status().content_count == 0


@pytest.mark.asyncio
async def test_manager_queued_refresh_rejects_replaced_source(docs_site):
    import json
    from unittest.mock import AsyncMock

    from agno.knowledge import DocsKnowledge
    from agno.os import AgentOS, OSManager
    from agno.os.manager.background_runs import BackgroundRunTools
    from agno.run import RunContext
    from agno.tools.knowledge import KnowledgeManagementTools

    docs, site = docs_site
    server = AgentOS(
        db=docs.db,
        knowledge=[docs],
        telemetry=False,
        manager=OSManager(
            model="openai:gpt-5.6-luna", manage_knowledge=True, access_docs=False, report_finished_work=False
        ),
    )
    app = server.get_app()
    tools = next(t for t in server.manager.tools if isinstance(t, KnowledgeManagementTools))
    runner = next(t for t in server.manager.tools if isinstance(t, BackgroundRunTools))
    runner.astart_background_run = AsyncMock(return_value='{"started": true, "run_id": "queued"}')
    ctx = RunContext(run_id="r", session_id="s")
    await tools.arefresh_knowledge(ctx)
    submitted = json.loads(runner.astart_background_run.await_args.args[2])
    url = "https://example.org/replacement"
    site[url + "/llms.txt"] = "- [Other](other.md)"
    site[url + "/other.md"] = "# Other\n\nReplacement site."
    replacement = DocsKnowledge(db=docs.db, name=docs.name, url=url, embedder=RecordingEmbedder())
    server.knowledge = [replacement]
    server.resync(app)
    with pytest.raises(ValueError, match="changed"):
        await server._workflows[0].arun(input=submitted)
    assert not replacement.list_pages().pages


@pytest.mark.asyncio
async def test_manager_exact_refresh_on_a_combined_docs_and_website_os(docs_site, website_site):
    import json

    from agno.os import AgentOS, OSManager
    from agno.run import RunContext
    from agno.tools.knowledge import KnowledgeManagementTools

    docs, guide = docs_site
    website, site = website_site
    guide[docs.url + "/llms.txt"] += "\n- [Extra](extra.md)"
    guide[docs.url + "/extra.md"] = "# Extra\n\nOther instructions."
    assert docs.refresh().indexed == 3
    # A partial index is unsafe to prune from, but one exact repair is safe.
    guide[docs.url + "/llms.txt"] = "- [Agent](agent.md)\n- [Broken](#)"
    assert website.refresh().indexed == 3
    os = AgentOS(
        db=docs.db,
        knowledge=[docs, website],
        manager=OSManager(
            model="openai:gpt-5.6-luna", manage_knowledge=True, access_docs=False, report_finished_work=False
        ),
        telemetry=False,
    )
    tools = next(t for t in os.manager.tools if isinstance(t, KnowledgeManagementTools))
    ctx = RunContext(run_id="test", session_id="test")
    targets = json.loads(await tools.alist_knowledge_bases(ctx))["knowledge_bases"]
    assert len(targets) == 2
    assert "ingest_url" not in tools.functions
    assert not json.loads(await tools.arefresh_knowledge(ctx))["ok"]
    ids = {t["type"]: t["id"] for t in targets}
    old_docs = docs.read_page("/agent.md")
    old_pricing = website.read_page("/pricing")
    guide[docs.url + "/agent.md"] += "# New guide\n\nLearn to write tools."
    site["/pricing.md"] = "# Pricing\n\nThe service costs ten credits."
    workflow = os._workflows[0]
    for kind, path in (("DocsKnowledge", "/agent.md"), ("WebsiteKnowledge", "/pricing")):
        result = await workflow.arun(
            input={"operation": "refresh_content", "knowledge_id": ids[kind], "content_ids": [path]}
        )
        report = json.loads(result.content)
        assert report["ok"] and report["changed"] == 1 and report["deleted"] == 0
        if kind == "DocsKnowledge":
            assert report["status"] == "completed" and report["warnings"] == ["incomplete_discovery"]
            assert docs.read_page("/agent.md").revision != old_docs.revision
            assert website.read_page("/pricing") == old_pricing
        else:
            assert website.read_page("/pricing").revision != old_pricing.revision
    status = json.loads(await tools.aget_knowledge_status(ctx, ids["DocsKnowledge"]))
    assert status["content_count"] == 3 and status["last_sync"]["indexed"] == 3
    with pytest.raises(ValueError, match="less than half"):
        await workflow.arun(input={"operation": "refresh_knowledge", "knowledge_id": ids["DocsKnowledge"]})
    assert len(docs.list_pages().pages) == 3


@pytest.mark.asyncio
async def test_native_refresh_counts_only_published_pages(docs_site):
    import httpx

    from agno.os import AgentOS

    docs, site = docs_site
    app = AgentOS(db=docs.db, knowledge=[docs], telemetry=False).get_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as api:
        del site[docs.url + "/tools.md"]
        assert (await docs.arefresh()).failed == 1
        config = (await api.get("/knowledge/config")).json()
        assert config["refresh"]["page_count"] == len(docs.list_pages().pages) == 1

        # A failed update keeps the previously published page available.
        del site[docs.url + "/agent.md"]
        assert (await docs.arefresh()).failed == 2
        config = (await api.get("/knowledge/config")).json()
        assert config["refresh"]["page_count"] == len(docs.list_pages().pages) == 1


@pytest.mark.asyncio
async def test_native_refresh_published_history_and_worker_restart(engine, monkeypatch):
    """Restart the queue between acceptance and claim, with no model or network access."""
    from unittest.mock import AsyncMock

    import httpx

    from agno.knowledge import DocsKnowledge
    from agno.knowledge.page import PageMoved
    from agno.os import AgentOS, QueueConfig
    from agno.os.job_queue import QueueWorker, queue_lifespan

    site = "https://local.example.org"
    pages = {f"{site}/{i}.md": f"# Test {i}\n\nExample {i}." for i in range(4)}
    index = list(pages)
    requests = []
    redirects = set()

    def fetch(self, url, max_bytes):
        requests.append(url)
        if url == site + "/llms.txt":
            return "\n".join(f"- [Example]({p})" for p in index)
        if url in redirects:
            raise PageMoved(site + "/login")
        return pages[url]

    monkeypatch.setattr(PageSource, "fetch", fetch)
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    embedder = RecordingEmbedder()

    def server():
        db = PostgresDb(db_engine=engine, id="native-refresh")
        kb = DocsKnowledge(name="Product", db=db, url=site, namespace="native", embedder=embedder)
        os = AgentOS(id="native", db=db, knowledge=[kb], queue=QueueConfig(durable=True, db=db), telemetry=False)
        return os, os.get_app(), kb

    def client(app):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local")

    os, app, kb = server()
    headers = {"Idempotency-Key": "promotion"}
    async with queue_lifespan(app, os), client(app) as api:
        assert (await api.get("/health")).status_code == 200
        assert (await api.get("/info")).status_code == 200
        response = await api.post("/knowledge/refresh", headers=headers)
        assert response.status_code == 202, response.text
        assert not embedder.calls and not requests

    os, app, kb = server()
    async with queue_lifespan(app, os), client(app) as api:
        worker = app.state.queue_worker

        async def finish(receipt):
            assert receipt.status_code == 202, receipt.text
            run_id = receipt.json()["run_id"]
            job = await worker.store.claim_job(worker.worker_id, os.queue.lock_grace_seconds)
            assert job and job["id"] == run_id
            await worker._execute_claimed(job)
            status = await api.get("/knowledge/refresh/" + run_id)
            assert status.status_code == 200, status.text
            return status.json()

        assert (await api.post("/knowledge/refresh", headers=headers)).json() == response.json()
        initial = await finish(response)
        assert initial["status"] == "COMPLETED", initial
        assert initial["report"]["new"] == 4 and len(embedder.calls) == 4
        repeat = await finish(await api.post("/knowledge/refresh"))
        assert repeat["report"]["status"] == "unchanged" and len(embedder.calls) == 4
        reindex = await finish(await api.post("/knowledge/refresh", json={"reindex": True}))
        assert reindex["status"] == "COMPLETED" and len(embedder.calls) == 8
        pages[index[0]] += "\nNew section."
        changed = await finish(await api.post("/knowledge/refresh"))
        assert changed["report"]["changed"] == changed["report"]["updated"] == 1
        assert changed["report"]["new"] == 0 and len(embedder.calls) == 9

        redirects.update(index)
        for force in (False, True):
            blocked = await finish(await api.post("/knowledge/refresh", json={"force": force}))
            assert blocked["status"] == "ERROR" and "no pages" in blocked["error"], blocked
            assert "redirect" in blocked["error"]
            assert len(kb.list_pages().pages) == 4
        redirects.remove(index[0])
        blocked = await finish(await api.post("/knowledge/refresh"))
        assert blocked["status"] == "ERROR" and "less than half" in blocked["error"], blocked
        assert len(kb.list_pages().pages) == 4
        history = (await api.get("/knowledge/config")).json()["refresh"]
        assert history["last_success"]["run_id"] == changed["run_id"]
        allowed = await finish(await api.post("/knowledge/refresh", json={"force": True}))
        assert allowed["status"] == "COMPLETED" and allowed["report"]["removed"] == 3
        redirects.clear()
        restored = await finish(await api.post("/knowledge/refresh"))
        assert restored["report"]["new"] == 3

        index.pop()
        missing = pages.pop(index[-1])
        failed = await finish(await api.post("/knowledge/refresh"))
        assert failed["status"] == "ERROR" and failed["report"]["failed"] == 1, failed
        assert len(kb.list_pages().pages) == 4
        pages[index[-1]] = missing
        del index[1:]
        guarded = await finish(await api.post("/knowledge/refresh", json={"reindex": True}))
        assert guarded["status"] == "ERROR" and "4" in guarded["error"] and "1" in guarded["error"], guarded
        assert len(kb.list_pages().pages) == 4
        forced = await finish(await api.post("/knowledge/refresh", json={"force": True}))
        assert forced["report"]["removed"] == 3, forced
        index.clear()
        empty = await finish(await api.post("/knowledge/refresh", json={"force": True}))
        assert empty["status"] == "ERROR" and len(kb.list_pages().pages) == 1
        history = (await api.get("/knowledge/config")).json()["refresh"]
        assert history["page_count"] == 1
        assert history["last_success"]["run_id"] == forced["run_id"]
        assert history["last_attempt"]["run_id"] == empty["run_id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_stage", [None, "dispatch", "write", "read"])
async def test_concurrent_refresh_idempotency_across_app_instances(engine, monkeypatch, failure_stage):
    import asyncio
    from unittest.mock import AsyncMock, Mock

    import httpx

    from agno.knowledge import DocsKnowledge
    from agno.knowledge.page import SyncReport
    from agno.os import AgentOS

    db = PostgresDb(db_engine=engine, id="concurrent-refresh")
    kb = DocsKnowledge(db=db, url="https://example.org", embedder=RecordingEmbedder())
    kb.arefresh = AsyncMock(return_value=SyncReport(status="unchanged"))

    def replica():
        app = AgentOS(db=db, knowledge=[kb], telemetry=False).get_app()
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local")

    async with replica() as first, replica() as second:
        headers = {"Idempotency-Key": str(uuid4())}
        if failure_stage in ("write", "read"):
            method = "upsert_run" if failure_stage == "write" else "get_run"
            with monkeypatch.context() as failure:
                failure.setattr(db, method, Mock(side_effect=RuntimeError(f"{failure_stage} failed")))
                rejected = await first.post("/knowledge/refresh", headers=headers)
                assert rejected.status_code == 503, rejected.text
                kb.arefresh.assert_not_called()
        if failure_stage == "dispatch":
            from agno.workflow import Workflow

            with monkeypatch.context() as failure:
                failure.setattr(Workflow, "arun", AsyncMock(side_effect=RuntimeError("dispatch failed")))
                with pytest.raises(RuntimeError, match="dispatch failed"):
                    await first.post("/knowledge/refresh", headers=headers)
        a, b = await asyncio.gather(
            first.post("/knowledge/refresh", headers=headers), second.post("/knowledge/refresh", headers=headers)
        )
        assert a.status_code == b.status_code == 202, (a.text, b.text)
        assert a.json() == b.json()
        for _ in range(100):
            result = await second.get("/knowledge/refresh/" + a.json()["run_id"])
            if result.json()["status"] == "COMPLETED":
                break
            await asyncio.sleep(0.05)
        assert result.json()["status"] == "COMPLETED", result.text
        kb.arefresh.assert_awaited_once()
