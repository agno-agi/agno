"""Unit tests for KnowledgeManagementTools and the knowledge REST routes it pairs with.

Section 1 exercises the toolkit against a real Knowledge with a SQLite contents db and a
local stub vector db. Website fixtures live in test_website_ingestion.

Section 2 exercises the router-level parent_id filter and the refresh route with a mocked
Knowledge behind FastAPI's TestClient.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import tempfile
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agno.db.sqlite import SqliteDb
from agno.knowledge.content import Content, ContentStatus
from agno.knowledge.document import Document
from agno.knowledge.knowledge import Knowledge
from agno.run import RunContext
from agno.tools.knowledge import KnowledgeManagementTools
from agno.utils.string import generate_id
from agno.vectordb.base import VectorDb

SITE_URL = "https://docs.example.com"
PAGE_A = "https://docs.example.com/a"
PAGE_B = "https://docs.example.com/b"


class StubVectorDb(VectorDb):
    """Local minimal vector db stub; records writes and content-id deletes."""

    def __init__(self) -> None:
        self.writes: List[tuple] = []
        self.deleted_content_ids: List[str] = []

    def create(self) -> None:
        pass

    async def async_create(self) -> None:
        pass

    def name_exists(self, name: str) -> bool:
        return False

    def async_name_exists(self, name: str) -> bool:
        return False

    def id_exists(self, id: str) -> bool:
        return False

    def content_hash_exists(self, content_hash: str, user_id: Optional[str] = None) -> bool:
        return False

    def upsert_available(self) -> bool:
        return False

    def insert(self, content_hash: str, documents: List[Document], filters=None, user_id: Optional[str] = None) -> None:
        self.writes.append((content_hash, user_id))

    async def async_insert(
        self, content_hash: str, documents: List[Document], filters=None, user_id: Optional[str] = None
    ) -> None:
        self.insert(content_hash, documents, filters, user_id)

    def upsert(self, content_hash: str, documents: List[Document], filters=None, user_id: Optional[str] = None) -> None:
        self.writes.append((content_hash, user_id))

    _replace_ingested_page = upsert

    async def async_upsert(
        self, content_hash: str, documents: List[Document], filters=None, user_id: Optional[str] = None
    ) -> None:
        self.upsert(content_hash, documents, filters, user_id)

    def search(self, query: str, limit: int = 5, filters=None, user_id: Optional[str] = None) -> List[Document]:
        return []

    async def async_search(
        self, query: str, limit: int = 5, filters=None, user_id: Optional[str] = None
    ) -> List[Document]:
        return []

    def drop(self) -> None:
        pass

    async def async_drop(self) -> None:
        pass

    def exists(self) -> bool:
        return True

    async def async_exists(self) -> bool:
        return True

    def delete(self) -> bool:
        return True

    def delete_by_id(self, id: str) -> bool:
        return True

    def delete_by_name(self, name: str) -> bool:
        return True

    def delete_by_metadata(self, metadata: Dict[str, Any]) -> bool:
        return True

    def update_metadata(self, content_id: str, metadata: Dict[str, Any]) -> None:
        pass

    def delete_by_content_id(self, content_id: str, user_id: Optional[str] = None) -> bool:
        self.deleted_content_ids.append(content_id)
        return True

    def get_supported_search_types(self) -> List[str]:
        return ["vector"]


def _make_kb(collection_id=None):
    db_file = os.path.join(tempfile.mkdtemp(), "contents.db")
    kb = Knowledge(id=collection_id, name="t", vector_db=StubVectorDb(), contents_db=SqliteDb(db_file=db_file))
    return kb, db_file


def _make_toolkit(kb: Knowledge, **kwargs) -> KnowledgeManagementTools:
    # Behaviour tests drive every tool, ingest_path included. The constructor defaults are
    # pinned by the registration tests instead.
    kwargs.setdefault("ingest_path", True)
    kwargs.setdefault("ingest_text", True)
    return KnowledgeManagementTools(knowledge=kb, **kwargs)


def _ctx(user_id: Optional[str] = "alice") -> RunContext:
    return RunContext(run_id="r1", session_id="s1", user_id=user_id)


def _rows(db_file: str):
    conn = sqlite3.connect(db_file)
    try:
        return conn.execute("SELECT id, name, user_id, status FROM agno_knowledge").fetchall()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Toolkit: registration
# ---------------------------------------------------------------------------


def test_registration_defaults():
    kb, _ = _make_kb()
    toolkit = KnowledgeManagementTools(knowledge=kb)

    expected = [
        "list_knowledge_bases",
        "get_knowledge_status",
        "list_content",
        "search_knowledge_content",
        "discover_pages",
        "ingest_url",
        "ingest_pages",
        "refresh_knowledge",
        "refresh_content",
        "remove_content",
    ]
    assert list(toolkit.functions.keys()) == expected
    assert list(toolkit.async_functions.keys()) == expected
    assert "ingest_pages" in toolkit.instructions


def test_read_only_toolkit_keeps_only_explicit_instructions():
    kb, _ = _make_kb()
    read_only = KnowledgeManagementTools(kb, ingest_url=False, refresh=False, remove_content=False)
    assert read_only.instructions is None
    search = KnowledgeManagementTools(kb, include_tools=["search_knowledge_content"], instructions="Cite the source.")
    assert search.instructions == "Cite the source."


def test_ingest_path_is_off_by_default_and_opts_in():
    kb, _ = _make_kb()

    assert "ingest_path" not in KnowledgeManagementTools(knowledge=kb).functions

    toolkit = KnowledgeManagementTools(knowledge=kb, ingest_path=True)
    assert "ingest_path" in toolkit.functions
    assert "ingest_path" in toolkit.async_functions


def test_remove_content_requires_confirmation_by_default():
    kb, _ = _make_kb()
    toolkit = KnowledgeManagementTools(knowledge=kb)

    assert toolkit.functions["remove_content"].requires_confirmation is True
    assert toolkit.async_functions["remove_content"].requires_confirmation is True
    # The other tools stay unguarded
    assert not toolkit.functions["ingest_url"].requires_confirmation
    assert not toolkit.functions["list_content"].requires_confirmation


def test_caller_supplied_confirmation_list_keeps_remove_content_gated():
    kb, _ = _make_kb()
    toolkit = KnowledgeManagementTools(knowledge=kb, requires_confirmation_tools=["ingest_url"])

    assert set(toolkit.requires_confirmation_tools) == {"remove_content", "ingest_url"}
    assert toolkit.functions["remove_content"].requires_confirmation is True
    assert toolkit.async_functions["remove_content"].requires_confirmation is True
    assert toolkit.functions["ingest_url"].requires_confirmation is True


def test_remove_content_false_drops_tool_and_sets_no_confirmation_flag():
    kb, _ = _make_kb()
    toolkit = KnowledgeManagementTools(knowledge=kb, remove_content=False)

    assert "remove_content" not in toolkit.functions
    assert "remove_content" not in toolkit.async_functions
    assert toolkit.requires_confirmation_tools == []


def test_ingest_flags_false_drop_the_write_tools():
    kb, _ = _make_kb()
    toolkit = KnowledgeManagementTools(knowledge=kb, ingest_url=False, ingest_text=False)

    assert list(toolkit.functions.keys()) == [
        "list_knowledge_bases",
        "get_knowledge_status",
        "list_content",
        "search_knowledge_content",
        "refresh_knowledge",
        "refresh_content",
        "remove_content",
    ]
    assert list(toolkit.async_functions.keys()) == [
        "list_knowledge_bases",
        "get_knowledge_status",
        "list_content",
        "search_knowledge_content",
        "refresh_knowledge",
        "refresh_content",
        "remove_content",
    ]


def test_enable_flags_are_gone_and_fail_loudly():
    # 2.x-era enable_* kwargs must not reach Toolkit and be silently ignored — a swallowed
    # enable_ingest=False would register the write tools the caller thinks it disabled.
    kb, _ = _make_kb()
    with pytest.raises(TypeError):
        KnowledgeManagementTools(knowledge=kb, enable_ingest=False)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        KnowledgeManagementTools(knowledge=kb, enable_remove=False)  # type: ignore[call-arg]


def test_requires_knowledge():
    with pytest.raises(ValueError, match="knowledge"):
        KnowledgeManagementTools(knowledge=None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Toolkit: ingest_url
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", ["shared", "user"])
async def test_multiple_collections_and_explicit_budgets(scope):
    from agno.knowledge import IngestionReport

    first, _ = _make_kb()
    second, _ = _make_kb(collection_id="second")
    tools = KnowledgeManagementTools([first, second], scope=scope, max_pages=2)
    ids = [item["id"] for item in json.loads(tools.list_knowledge_bases(_ctx()))["knowledge_bases"]]
    assert ids == ["t", "second"]
    with patch.object(second, "aingest", return_value=IngestionReport()) as ingest:
        assert not json.loads(tools.ingest_url(_ctx(), SITE_URL))["ok"]
        assert not json.loads(tools.ingest_pages(_ctx(), [PAGE_A] * 3, ids[1]))["ok"]
        ingest.assert_not_called()
        assert json.loads(await tools.aingest_pages(_ctx(), [PAGE_A, PAGE_B], ids[1]))["ok"]
        ingest.assert_awaited_once_with(
            urls=[PAGE_A, PAGE_B], max_pages=2, user_id="alice" if scope == "user" else None
        )


def test_ingest_text_sync_lands_named_row():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb)

    report = json.loads(toolkit.ingest_text(_ctx(), name="mydoc", text="hello world"))

    assert report["ok"] is True
    assert report["name"] == "mydoc"
    rows = _rows(db_file)
    assert len(rows) == 1
    assert rows[0][1] == "mydoc"
    assert rows[0][3] == "completed"
    assert rows[0][2] is None  # shared scope


def test_aingest_text_lands_named_row_with_user_scope():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb, scope="user")

    report = json.loads(asyncio.run(toolkit.aingest_text(_ctx(user_id="alice"), name="mydoc", text="hello world")))

    assert report["ok"] is True
    rows = _rows(db_file)
    assert len(rows) == 1
    assert rows[0][1] == "mydoc"
    assert rows[0][2] == "alice"


def test_ingest_text_returned_id_matches_db_row():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb)

    sync_report = json.loads(toolkit.ingest_text(_ctx(), name="mydoc", text="hello world"))
    async_report = json.loads(asyncio.run(toolkit.aingest_text(_ctx(), name="otherdoc", text="hello again")))

    row_ids = {row[0] for row in _rows(db_file)}
    assert sync_report["id"] in row_ids
    assert async_report["id"] in row_ids


# ---------------------------------------------------------------------------
# Toolkit: list_content
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_private_text_is_never_listed_searched_or_removed_by_shared_tools():
    kb, _ = _make_kb()
    private = _make_toolkit(kb, scope="user")
    shared = _make_toolkit(kb)
    ident = json.loads(private.ingest_text(_ctx(), "secret", "private text"))["id"]
    kb.asearch = AsyncMock(return_value=[Document(content="secret", content_id=ident)])
    assert "secret" not in await shared.asearch_knowledge_content(_ctx(), "query")
    assert "secret" in await private.asearch_knowledge_content(_ctx(), "query")
    for tools, ctx in [(shared, _ctx()), (private, _ctx("bob"))]:
        assert json.loads(await tools.alist_content(ctx))["total_rows"] == 0
        assert not json.loads(tools.remove_content(ctx, ident))["ok"]
    assert json.loads(await private.aremove_content(_ctx(), ident))["ok"]


def test_text_and_folder_ids_are_scoped_to_the_collection():
    kb, _ = _make_kb()
    other = Knowledge(db=kb.db, name="other", vector_db=kb.vector_db)
    first, second = _make_toolkit(kb), _make_toolkit(other)
    folder = _make_folder()
    for toolkit in (first, second):
        assert json.loads(toolkit.ingest_text(_ctx(), "same", "body"))["ok"]
        assert json.loads(toolkit.ingest_path(_ctx(), folder))["ok"]
    left, right = [{row.id for row in base.get_content()[0]} for base in (kb, other)]
    assert len(left) == len(right) == 4
    assert left.isdisjoint(right)
    kb.insert(name="same", text_content="updated")
    other.insert(path=folder)
    assert {row.id for row in kb.get_content()[0]} == left
    assert {row.id for row in other.get_content()[0]} == right


def test_removal_refuses_foreign_children_before_mutation():
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    root = json.loads(tools.ingest_text(_ctx(), "root", "body"))["id"]
    private = json.loads(_make_toolkit(kb, scope="user").ingest_text(_ctx(), "secret", "private"))["id"]
    row = kb.db.get_knowledge_content(root)
    row.metadata = {"_agno": {"children": [private]}}
    kb.db.upsert_knowledge_content(row)
    assert not json.loads(tools.remove_content(_ctx(), root))["ok"]
    assert kb.get_content_by_id(private) and kb.get_content_by_id(root)
    assert not kb.vector_db.deleted_content_ids


@pytest.mark.asyncio
async def test_search_excludes_private_rows_before_reranking():
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    shared = json.loads(await tools.aingest_text(_ctx(), "doc", "body"))["id"]
    private = json.loads(await _make_toolkit(kb, scope="user").aingest_text(_ctx(), "secret", "private"))["id"]
    docs = [Document(content="secret", content_id=private), Document(content="body", content_id=shared)]
    kb.vector_db.async_search = AsyncMock(return_value=docs)
    kb.reranker = MagicMock()
    kb.reranker.arerank = AsyncMock(return_value=docs[1:])
    result = json.loads(await tools.asearch_knowledge_content(_ctx(), "query", limit=1))
    assert result["results"][0]["content_id"] == shared
    assert kb.reranker.arerank.await_args.kwargs["documents"] == docs[1:]


@pytest.mark.asyncio
async def test_tool_sync_bridge_rejects_thread_local_catalog():
    kb = Knowledge(db=SqliteDb(db_url="sqlite:///:memory:"), name="local", vector_db=StubVectorDb())
    tools = _make_toolkit(kb)
    assert json.loads(await tools.aingest_text(_ctx(), "doc", "body"))["ok"]
    assert "tools.alist_content() with in-memory SQLite" in tools.list_content(_ctx())
    assert json.loads(await tools.alist_content(_ctx()))["total_rows"] == 1


def test_filtered_capabilities_are_not_advertised_or_callable():
    kb, _ = _make_kb()
    tools = _make_toolkit(kb, exclude_tools=["ingest_text"])
    assert "ingest_text" not in json.loads(tools.list_knowledge_bases(_ctx()))["knowledge_bases"][0]["capabilities"]
    assert not json.loads(tools.ingest_text(_ctx(), "doc", "body"))["ok"]


@pytest.mark.asyncio
async def test_search_respects_limit_after_filtering_without_a_reranker():
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    ident = json.loads(await tools.aingest_text(_ctx(), "doc", "body"))["id"]
    kb.asearch = AsyncMock(return_value=[Document(content=str(i), content_id=ident) for i in range(5)])
    result = json.loads(await tools.asearch_knowledge_content(_ctx(), "query", limit=2))
    assert [item["text"] for item in result["results"]] == ["0", "1"]


def test_bad_url_does_not_consume_the_run_budget():
    from agno.knowledge import IngestionReport

    kb, _ = _make_kb()
    kb.allowed_hosts = ["docs.example.com"]
    tools, ctx = _make_toolkit(kb, max_pages=1), _ctx()
    with patch.object(kb, "ingest", return_value=IngestionReport()) as ingest:
        assert not json.loads(tools.ingest_url(ctx, "https://other.example.com"))["ok"]
        assert json.loads(tools.ingest_pages(ctx, [PAGE_A]))["ok"]
        ingest.assert_called_once()


def test_pagination_and_collection_isolation():
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    ids = {json.loads(tools.ingest_text(_ctx(), name, name))["id"] for name in ["first", "second"]}
    assert {json.loads(tools.list_content(_ctx(), page=i, limit=1))["content"][0]["id"] for i in (1, 2)} == ids
    other = _make_toolkit(Knowledge(db=kb.db, name="other", vector_db=kb.vector_db))
    assert not json.loads(other.remove_content(_ctx(), next(iter(ids))))["ok"]
    assert json.loads(tools.list_content(_ctx()))["total_rows"] == 2


def test_remove_content_unknown_id_returns_error_envelope():
    kb, _ = _make_kb()
    toolkit = _make_toolkit(kb)

    removed = json.loads(toolkit.remove_content(_ctx(), "no-such-id"))
    assert removed == {"ok": False, "error": "Content not found or not owned, not removed"}

    aremoved = json.loads(asyncio.run(toolkit.aremove_content(_ctx(), "no-such-id")))
    assert aremoved == {"ok": False, "error": "Content not found or not owned, not removed"}


# ---------------------------------------------------------------------------
# Toolkit: error envelopes, never raises
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "operation,method,args",
    [
        ("ingest_url", "ingest", [SITE_URL]),
        ("list_content", "_owned_contents", []),
        ("ingest_text", "insert", ["name", "body"]),
    ],
)
@pytest.mark.parametrize("error", [RuntimeError, ValueError])
def test_errors_do_not_leak_provider_details(operation, method, args, error):
    kb, _ = _make_kb()
    with patch.object(kb, method, side_effect=error("private provider details")):
        result = getattr(_make_toolkit(kb), operation)(_ctx(), *args)
    assert not json.loads(result)["ok"] and "private provider details" not in result


def _mock_router_knowledge() -> MagicMock:
    mock = MagicMock(spec=Knowledge)
    mock.page_store = None
    mock.name = "test-kb"
    mock.id = "test-kb-id"
    mock.db_id = "test-db"
    mock.knowledge_id = "test-kb-id"
    mock.aget_content = AsyncMock(return_value=([], 0))
    return mock


def _build_client(knowledge: MagicMock) -> TestClient:
    from agno.os.routers.knowledge import get_knowledge_router
    from agno.os.settings import AgnoAPISettings

    app = FastAPI()
    router = get_knowledge_router(knowledge_instances=[knowledge], settings=AgnoAPISettings())
    app.include_router(router)
    return TestClient(app)


def _content(content_id: str, name: str, metadata: Optional[Dict[str, Any]] = None, user_id: Optional[str] = None):
    return Content(
        id=content_id,
        name=name,
        metadata=metadata,
        status=ContentStatus.COMPLETED,
        user_id=user_id,
        created_at=1700000000,
        updated_at=1700000000,
    )


class TestGetContentParentIdFilter:
    def _knowledge_with_rows(self):
        site = _content("site-1", "docs.example.com", metadata={"_agno": {"children": ["page-a", "page-b"]}})
        page_a = _content("page-a", "docs.example.com/a", metadata={"_agno": {"parent_id": "site-1"}})
        page_b = _content("page-b", "docs.example.com/b", metadata={"_agno": {"parent_id": "site-1"}})
        stray = _content("page-x", "other.example.com/x", metadata={"_agno": {"parent_id": "site-2"}})
        loose = _content("doc-1", "loose-doc", metadata={"foo": "bar"})
        rows = [site, page_a, page_b, stray, loose]
        knowledge = _mock_router_knowledge()
        knowledge.aget_content = AsyncMock(return_value=(rows, len(rows)))
        return knowledge

    def test_parent_id_returns_only_matching_page_rows(self):
        knowledge = self._knowledge_with_rows()
        client = _build_client(knowledge)

        response = client.get("/knowledge/content?parent_id=site-1")

        assert response.status_code == 200
        body = response.json()
        assert [entry["id"] for entry in body["data"]] == ["page-a", "page-b"]
        assert body["meta"]["total_count"] == 2

        # The route fetches every row for the base and filters in the route
        call_kwargs = knowledge.aget_content.call_args.kwargs
        assert "limit" not in call_kwargs

    def test_parent_id_no_match_returns_empty(self):
        knowledge = self._knowledge_with_rows()
        client = _build_client(knowledge)

        response = client.get("/knowledge/content?parent_id=site-404")

        assert response.status_code == 200
        body = response.json()
        assert body["data"] == []
        assert body["meta"]["total_count"] == 0

    def test_parent_id_filter_paginates_but_counts_all_matches(self):
        knowledge = self._knowledge_with_rows()
        client = _build_client(knowledge)

        response = client.get("/knowledge/content?parent_id=site-1&limit=1&page=2")

        assert response.status_code == 200
        body = response.json()
        assert [entry["id"] for entry in body["data"]] == ["page-b"]
        assert body["meta"]["total_count"] == 2

    def test_without_parent_id_all_rows_returned(self):
        knowledge = self._knowledge_with_rows()
        client = _build_client(knowledge)

        response = client.get("/knowledge/content")

        assert response.status_code == 200
        body = response.json()
        assert len(body["data"]) == 5
        assert body["meta"]["total_count"] == 5


class TestRefreshContentRoute:
    def test_refresh_unknown_content_returns_404(self):
        knowledge = _mock_router_knowledge()
        knowledge.aget_content_by_id = AsyncMock(return_value=None)
        client = _build_client(knowledge)

        response = client.post("/knowledge/content/no-such-id/refresh")

        assert response.status_code == 404

    def test_refresh_row_without_source_url_returns_400(self):
        knowledge = _mock_router_knowledge()
        existing = _content("doc-1", "loose-doc", metadata={"foo": "bar"})
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        client = _build_client(knowledge)

        response = client.post("/knowledge/content/doc-1/refresh")

        assert response.status_code == 400

    def test_refresh_reconstructable_row_schedules_background_ingest(self):
        content_hash = "stable-hash"
        content_id = generate_id(content_hash)
        knowledge = _mock_router_knowledge()
        knowledge._build_content_hash = MagicMock(return_value=content_hash)
        existing = _content(
            content_id,
            "docs.example.com",
            metadata={"_agno": {"source_url": SITE_URL, "source_type": "sitemap"}},
        )
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        client = _build_client(knowledge)

        with patch("agno.os.routers.knowledge.knowledge.process_content", new=AsyncMock()) as process_content:
            response = client.post(f"/knowledge/content/{content_id}/refresh")

        assert response.status_code == 202
        body = response.json()
        assert body["id"] == content_id
        assert body["status"] == "processing"

        # The background task re-ingests the reconstructed Content through the sitemap reader
        process_content.assert_awaited_once()
        args = process_content.await_args.args
        assert args[0] is knowledge
        reconstructed = args[1]
        assert reconstructed.url == SITE_URL
        assert reconstructed.id == content_id
        assert args[2] == "sitemap"

    def test_refresh_unmatchable_row_returns_400(self):
        # The stored id cannot be reproduced from the row's fields -> explicit 400, no task
        knowledge = _mock_router_knowledge()
        knowledge._build_content_hash = MagicMock(return_value="different-hash")
        existing = _content(
            "id-that-wont-match",
            "docs.example.com",
            metadata={"_agno": {"source_url": SITE_URL}},
        )
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        client = _build_client(knowledge)

        with patch("agno.os.routers.knowledge.knowledge.process_content", new=AsyncMock()) as process_content:
            response = client.post("/knowledge/content/id-that-wont-match/refresh")

        assert response.status_code == 400
        process_content.assert_not_awaited()


# ---------------------------------------------------------------------------
# Review-round hardening: fail-closed scope, honest envelopes, reader identity
# ---------------------------------------------------------------------------


def test_user_scope_without_user_id_fails_closed():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb, scope="user")

    report = json.loads(asyncio.run(toolkit.aingest_text(_ctx(user_id=None), name="secret", text="private notes")))

    def rows_or_empty():
        try:
            return _rows(db_file)
        except sqlite3.OperationalError:
            return []  # nothing was ever written, so the table does not exist

    assert report["ok"] is False
    assert "user_id" in report["error"]
    assert rows_or_empty() == [], "nothing may land in the shared bucket when user scope has no user"
    sync_report = json.loads(toolkit.ingest_text(_ctx(user_id=None), name="secret", text="private notes"))
    assert sync_report["ok"] is False and rows_or_empty() == []


def test_ingest_text_reports_failed_row():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb)

    def failing_insert(*args, **kwargs):
        raise RuntimeError("embed down")

    kb.vector_db.insert = failing_insert
    kb.vector_db.async_insert = failing_insert

    report = json.loads(toolkit.ingest_text(_ctx(), name="doomed", text="text"))

    assert report["ok"] is False, "a FAILED row must not be reported as ok"
    rows = _rows(db_file)
    assert rows and rows[0][1] == "doomed"
    assert "embed down" not in str(report) + toolkit.list_content(_ctx()) + toolkit.get_knowledge_status(_ctx())


def test_remove_content_reports_refused_delete():
    kb, db_file = _make_kb()
    # A shared row (user_id None): core refuses a scoped delete of shared content
    kb.insert(name="shared-doc", text_content="for everyone", user_id=None)
    toolkit = _make_toolkit(kb, scope="user")
    row_id = _rows(db_file)[0][0]

    report = json.loads(toolkit.remove_content(_ctx(user_id="alice"), row_id))

    assert report["ok"] is False
    assert "not removed" in report["error"]
    assert _rows(db_file), "the shared row must still exist"


class TestRefreshReaderIdentity:
    def test_refresh_uses_recorded_reader_id(self):
        content_hash = "stable-hash"
        content_id = generate_id(content_hash)
        knowledge = _mock_router_knowledge()
        knowledge._build_content_hash = MagicMock(return_value=content_hash)
        existing = _content(
            content_id,
            "x.com",
            metadata={"_agno": {"source_url": "https://x.com/llms.txt", "source_type": "url", "reader_id": "llms_txt"}},
        )
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        client = _build_client(knowledge)

        with patch("agno.os.routers.knowledge.knowledge.process_content", new=AsyncMock()) as process_content:
            response = client.post(f"/knowledge/content/{content_id}/refresh")

        assert response.status_code == 202
        assert process_content.await_args.args[2] == "llms_txt"

    def test_refresh_without_reader_record_refuses_to_guess(self):
        content_hash = "stable-hash"
        content_id = generate_id(content_hash)
        knowledge = _mock_router_knowledge()
        knowledge._build_content_hash = MagicMock(return_value=content_hash)
        # An llms.txt-shaped row with no reader record: guessing would rewrite the site
        existing = _content(
            content_id,
            "x.com",
            metadata={"_agno": {"source_url": "https://x.com/llms.txt", "source_type": "url"}},
        )
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        client = _build_client(knowledge)

        response = client.post(f"/knowledge/content/{content_id}/refresh")

        assert response.status_code == 400
        assert "re-ingest" in response.json()["detail"]


def test_toolkit_rejects_vector_only_knowledge():
    knowledge = Knowledge(name="vector-only", vector_db=StubVectorDb())

    with pytest.raises(ValueError, match=r"Knowledge\(db="):
        KnowledgeManagementTools(knowledge=knowledge)


def test_remove_content_reports_vector_store_failure():
    kb, _ = _make_kb()
    toolkit = _make_toolkit(kb)
    report = json.loads(toolkit.ingest_text(_ctx(), "doc", "text"))

    kb.vector_db.delete_by_content_id = lambda content_id, user_id=None: False
    result = json.loads(toolkit.remove_content(_ctx(), report["id"]))

    assert result["ok"] is False
    assert "vector store failed" in result["error"]


class TestDeleteContentRouteVectorFailure:
    def test_delete_returns_500_when_vector_delete_fails(self):
        knowledge = _mock_router_knowledge()
        existing = _content("row-1", "docs.example.com", metadata={})
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        knowledge.aremove_content_by_id = AsyncMock(return_value=False)
        client = _build_client(knowledge)

        response = client.delete("/knowledge/content/row-1")

        assert response.status_code == 500
        assert "vector deletion failed" in response.json()["detail"]

    def test_delete_succeeds_when_removal_reports_true(self):
        knowledge = _mock_router_knowledge()
        existing = _content("row-1", "docs.example.com", metadata={})
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        knowledge.aremove_content_by_id = AsyncMock(return_value=True)
        client = _build_client(knowledge)

        response = client.delete("/knowledge/content/row-1")

        assert response.status_code == 200


class TestDeleteAllRouteAggregation:
    def test_delete_all_returns_500_when_any_removal_fails(self):
        knowledge = _mock_router_knowledge()
        knowledge.aremove_all_content = AsyncMock(return_value=False)
        client = _build_client(knowledge)

        response = client.delete("/knowledge/content")

        assert response.status_code == 500
        assert "not fully removed" in response.json()["detail"]

    def test_delete_all_succeeds_when_aggregate_is_true(self):
        knowledge = _mock_router_knowledge()
        knowledge.aremove_all_content = AsyncMock(return_value=True)
        client = _build_client(knowledge)

        response = client.delete("/knowledge/content")

        assert response.status_code == 200
        assert response.json() == "success"


class TestRemoteParentIdFilter:
    def test_parent_id_on_remote_knowledge_returns_501(self):
        from agno.remote.base import RemoteKnowledge

        knowledge = MagicMock(spec=RemoteKnowledge)
        knowledge.name = "remote"
        knowledge.id = "remote-kb"
        knowledge.db_id = None
        knowledge.knowledge_id = "remote-kb"
        client = _build_client(knowledge)

        response = client.get("/knowledge/content", params={"parent_id": "site-1"})

        assert response.status_code == 501
        assert "parent_id" in response.json()["detail"]


# ===========================================================================
# ingest_path (files and folders) and refresh-by-path
# ===========================================================================


def _make_folder() -> str:
    folder = tempfile.mkdtemp()
    with open(os.path.join(folder, "a.txt"), "w") as handle:
        handle.write("alpha file text")
    with open(os.path.join(folder, "b.txt"), "w") as handle:
        handle.write("beta file text")
    return folder


def test_removing_folder_preserves_independently_ingested_file(tmp_path):
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    file = tmp_path / "notes.txt"
    file.write_text("These notes also belong to an independent upload.")
    folder = json.loads(tools.ingest_path(_ctx(), str(tmp_path)))
    standalone = json.loads(tools.ingest_path(_ctx(), str(file)))
    assert folder["ok"] and standalone["ok"]
    assert json.loads(tools.remove_content(_ctx(), folder["site_id"]))["ok"]
    assert kb.get_content_by_id(standalone["site_id"]) is not None
    assert standalone["site_id"] not in kb.vector_db.deleted_content_ids


def test_stale_parent_cannot_delete_reassigned_file():
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    folder = _make_folder()
    first = json.loads(tools.ingest_path(_ctx(), folder))["site_id"]
    second = json.loads(tools.ingest_path(_ctx(), _make_folder()))["site_id"]
    row = kb.db.get_knowledge_content(first)
    child = kb.db.get_knowledge_content(second).metadata["_agno"]["children"][0]
    row.metadata["_agno"]["children"].append(child)
    kb.db.upsert_knowledge_content(row)
    assert not json.loads(tools.ingest_path(_ctx(), folder))["ok"]
    assert not json.loads(tools.remove_content(_ctx(), first))["ok"]
    assert kb.get_content_by_id(child)
    assert not kb.vector_db.deleted_content_ids


def test_folder_failure_details_are_not_sent_to_the_model():
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    original = kb._load_from_path

    def fail_one(content, *args, **kwargs):
        if content.path.endswith("a.txt"):
            raise RuntimeError("private driver detail")
        return original(content, *args, **kwargs)

    with patch.object(kb, "_load_from_path", side_effect=fail_one):
        report = json.loads(tools.ingest_path(_ctx(), _make_folder()))
    assert not report["ok"] and report["pages"] == 1 and len(report["failed"]) == 1
    assert "private driver detail" not in str(report) + tools.list_content(_ctx())


def test_catalog_only_toolkit_cannot_orphan_vectors():
    kb, _ = _make_kb()
    ident = json.loads(_make_toolkit(kb).ingest_text(_ctx(), "shared", "text"))["id"]
    catalog = KnowledgeManagementTools(Knowledge(db=kb.db, name=kb.name))
    assert not json.loads(catalog.remove_content(_ctx(), ident))["ok"]
    assert kb.get_content_by_id(ident)
    assert "remove_content" not in catalog.functions


def test_ingest_path_folder_sync_reports_and_writes_rows():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb)
    folder = _make_folder()

    report = json.loads(toolkit.ingest_path(_ctx(), folder))

    assert report["ok"] is True
    assert report["status"] == "completed"
    assert report["status_message"] == "2 of 2 files loaded"
    assert report["pages"] == 2
    assert report["page_rows"] == 2
    assert report["failed"] == []
    assert isinstance(report["seconds"], (int, float))

    rows = _rows(db_file)
    assert len(rows) == 3  # one folder row + two file rows
    assert report["site_id"] in {row[0] for row in rows}
    folder_row = kb.get_content_by_id(report["site_id"])
    assert folder_row is not None
    assert folder_row.name == os.path.basename(folder)
    assert {row[1] for row in rows} == {os.path.basename(folder), "a.txt", "b.txt"}


def test_aingest_path_folder_reports_and_writes_rows():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb)
    folder = _make_folder()

    report = json.loads(asyncio.run(toolkit.aingest_path(_ctx(), folder)))

    assert report["ok"] is True
    assert report["status_message"] == "2 of 2 files loaded"
    assert report["pages"] == 2
    assert report["page_rows"] == 2
    assert "seconds" in report
    rows = _rows(db_file)
    assert len(rows) == 3
    assert report["site_id"] in {row[0] for row in rows}


def test_ingest_path_single_file_reports_matching_row():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb)
    file_path = os.path.join(tempfile.mkdtemp(), "solo.txt")
    with open(file_path, "w") as handle:
        handle.write("solo file text")

    report = json.loads(toolkit.ingest_path(_ctx(), file_path))

    assert report["ok"] is True
    assert report["status"] == "completed"
    # A single file has no children, so the folder-only fields stay unset.
    assert report["pages"] is None
    assert "page_rows" not in report
    rows = _rows(db_file)
    assert len(rows) == 1
    assert report["site_id"] == rows[0][0]
    assert report["name"] == rows[0][1] == "solo.txt"


def test_aingest_path_single_file_reports_matching_row():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb)
    file_path = os.path.join(tempfile.mkdtemp(), "solo.txt")
    with open(file_path, "w") as handle:
        handle.write("solo file text")

    report = json.loads(asyncio.run(toolkit.aingest_path(_ctx(), file_path)))

    assert report["ok"] is True
    rows = _rows(db_file)
    assert len(rows) == 1
    assert report["site_id"] == rows[0][0]


def test_ingest_path_user_scope_writes_run_user_id():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb, scope="user")
    folder = _make_folder()

    report = json.loads(toolkit.ingest_path(_ctx(user_id="alice"), folder))

    assert report["ok"] is True
    rows = _rows(db_file)
    assert len(rows) == 3
    assert all(row[2] == "alice" for row in rows)
    folder_row = kb.get_content_by_id(report["site_id"], user_id="alice")
    assert folder_row is not None and folder_row.user_id == "alice"


def test_ingest_path_missing_path_returns_error_envelope():
    kb, db_file = _make_kb()
    toolkit = _make_toolkit(kb)
    missing = os.path.join(tempfile.mkdtemp(), "gone")

    def rows_or_empty():
        try:
            return _rows(db_file)
        except sqlite3.OperationalError:
            return []  # nothing was ever written, so the table does not exist

    # The toolkit pre-checks existence and names the real problem, writing nothing
    report = json.loads(toolkit.ingest_path(_ctx(), missing))
    assert report == {"ok": False, "error": f"path does not exist: {missing}"}
    assert rows_or_empty() == []

    areport = json.loads(asyncio.run(toolkit.aingest_path(_ctx(), missing)))
    assert areport == {"ok": False, "error": f"path does not exist: {missing}"}
    assert rows_or_empty() == []


def test_ingest_path_error_returns_envelope():
    kb, _ = _make_kb()
    toolkit = _make_toolkit(kb)

    def boom(**kwargs):
        raise RuntimeError("disk exploded")

    kb.insert = boom  # type: ignore[method-assign]
    real_dir = tempfile.mkdtemp()
    result = json.loads(toolkit.ingest_path(_ctx(), real_dir))
    assert result == {"ok": False, "error": "ingest_path failed (RuntimeError). Check the server logs."}


def test_list_content_groups_folder_like_site():
    kb, _ = _make_kb()
    toolkit = _make_toolkit(kb)
    folder = _make_folder()
    report = json.loads(toolkit.ingest_path(_ctx(), folder))

    listing = json.loads(toolkit.list_content(_ctx()))

    assert listing["total_rows"] == 3
    parent = next(item for item in listing["content"] if item["kind"] == "folder")
    assert parent["id"] == report["site_id"] and parent["child_count"] == 2
    assert [item["parent_id"] for item in listing["content"] if item["kind"] == "file"] == [parent["id"]] * 2


class TestRefreshByPathRoute:
    def test_refresh_path_row_schedules_background_ingest(self):
        content_hash = "stable-hash"
        content_id = generate_id(content_hash)
        knowledge = _mock_router_knowledge()
        knowledge._ainsert_hash = AsyncMock(return_value=content_hash)
        existing = _content(
            content_id,
            "product-docs",
            metadata={"_agno": {"source_path": "/data/product-docs", "source_type": "folder"}},
        )
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        client = _build_client(knowledge)

        with patch("agno.os.routers.knowledge.knowledge.process_content", new=AsyncMock()) as process_content:
            response = client.post(f"/knowledge/content/{content_id}/refresh")

        assert response.status_code == 202
        body = response.json()
        assert body["id"] == content_id
        assert body["status"] == "processing"

        # The background task re-ingests the reconstructed Content from its recorded path
        process_content.assert_awaited_once()
        args = process_content.await_args.args
        assert args[0] is knowledge
        reconstructed = args[1]
        assert reconstructed.path == "/data/product-docs"
        assert reconstructed.url is None
        assert reconstructed.id == content_id
        assert reconstructed.user_id is None
        assert reconstructed.metadata is None  # only _agno bookkeeping was stored
        # Path refreshes pick readers by file extension, never a recorded URL reader
        assert args[2] is None

    def test_refresh_unmatchable_path_row_returns_400(self):
        # The stored id cannot be reproduced from the row's fields -> explicit 400, no task
        knowledge = _mock_router_knowledge()
        knowledge._ainsert_hash = AsyncMock(return_value="different-hash")
        existing = _content(
            "path-id-that-wont-match",
            "product-docs",
            metadata={"_agno": {"source_path": "/data/product-docs"}},
        )
        knowledge.aget_content_by_id = AsyncMock(return_value=existing)
        client = _build_client(knowledge)

        with patch("agno.os.routers.knowledge.knowledge.process_content", new=AsyncMock()) as process_content:
            response = client.post("/knowledge/content/path-id-that-wont-match/refresh")

        assert response.status_code == 400
        assert "re-ingest the path" in response.json()["detail"]
        process_content.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("enforce_tools", [True, False])
async def test_managed_and_ordinary_capabilities_do_not_cross(enforce_tools):
    from agno.db.postgres import PostgresDb
    from agno.knowledge import DocsKnowledge, WebsiteKnowledge
    from agno.knowledge.page import SyncReport
    from agno.os.authz.provider import AuthorizationContext
    from agno.os.authz.scope_provider import ScopeAuthorizationProvider
    from agno.run.authorization import RunAuthorization

    db = PostgresDb(db_url="postgresql+psycopg://localhost/offline")
    docs = DocsKnowledge(db=db, name="Docs", url="https://docs.example.com")
    website = WebsiteKnowledge(db=db, name="Website", url="https://example.com")
    managed = KnowledgeManagementTools([docs, website])
    assert "read_knowledge_page" in managed.functions
    assert {"ingest_url", "remove_content"}.isdisjoint(managed.functions)
    ordinary, _ = _make_kb()
    mixed = KnowledgeManagementTools([docs, website, ordinary])
    ctx = _ctx()
    targets = json.loads(mixed.list_knowledge_bases(ctx))["knowledge_bases"]
    docs_id = targets[0]["id"]
    assert not json.loads(mixed.ingest_url(ctx, SITE_URL, knowledge_id=docs_id))["ok"]
    assert not json.loads(mixed.read_knowledge_page(ctx, "/a", knowledge_id=targets[2]["id"]))["ok"]
    with patch.object(docs, "arefresh", return_value=SyncReport(status="completed")) as refresh:
        assert json.loads(await mixed.arefresh_content(ctx, ["/a.md"], docs_id))["ok"]
        refresh.assert_awaited_once_with(paths=["/a.md"])
    ctx.authorization = RunAuthorization(
        ScopeAuthorizationProvider(),
        AuthorizationContext(principal_id="alice", scopes=["knowledge:read"]),
        enforce_tools=enforce_tools,
    )
    assert json.loads(mixed.list_knowledge_bases(ctx))["ok"]
    with pytest.raises(PermissionError):
        await mixed.arefresh_knowledge(ctx, docs_id)
    with pytest.raises(PermissionError):
        mixed.remove_content(ctx, "row", targets[2]["id"])


@pytest.mark.parametrize("owner", [None, "alice"])
def test_toolkit_updates_python_text_and_folder_in_place(owner):
    kb, _ = _make_kb()
    folder = _make_folder()
    kb.insert(name="intro", text_content="original", user_id=owner)
    kb.insert(path=folder, user_id=owner)
    original = {row.name: row.id for row in kb.get_content(user_id=owner)[0]}
    tools = _make_toolkit(kb, scope="user" if owner else "shared")
    assert json.loads(tools.ingest_text(_ctx(), "intro", "changed"))["id"] == original["intro"]
    assert json.loads(tools.ingest_path(_ctx(), folder))["site_id"] == original[os.path.basename(folder)]
    assert {r.id for r in kb.get_content(user_id=owner)[0]} == set(original.values())
    other = _make_toolkit(Knowledge(name="other", db=kb.db, vector_db=kb.vector_db), scope=tools.scope)
    assert json.loads(other.ingest_text(_ctx(), "intro", "changed"))["id"] != original["intro"]
    assert json.loads(other.ingest_path(_ctx(), folder))["site_id"] != original[os.path.basename(folder)]


def test_sync_tools_use_sync_storage_and_search():
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    kb.vector_db.async_insert = AsyncMock(side_effect=AssertionError("async insert"))
    kb.vector_db.async_search = AsyncMock(side_effect=AssertionError("async search"))
    for name in ("first", "second"):
        ident = json.loads(tools.ingest_text(_ctx(), name, "text"))["id"]
        kb.vector_db.search = MagicMock(return_value=[Document(content=name, content_id=ident)])
        result = json.loads(tools.search_knowledge_content(_ctx(), name))
        assert result["results"][0]["text"] == name
    kb.vector_db.async_insert.assert_not_called()
    kb.vector_db.async_search.assert_not_called()


def test_search_outage_and_unverifiable_results_are_not_empty_successes(caplog):
    kb, _ = _make_kb()
    tools = _make_toolkit(kb)
    ident = json.loads(tools.ingest_text(_ctx(), "intro", "text"))["id"]
    kb.vector_db.search = MagicMock(side_effect=RuntimeError("private provider detail"))
    result = tools.search_knowledge_content(_ctx(), "query")
    assert not json.loads(result)["ok"] and "private provider detail" not in result
    assert "search_knowledge_content failed" in caplog.text
    kb.vector_db.search = MagicMock(return_value=[Document(content="secret")])
    result = tools.search_knowledge_content(_ctx(), "query")
    assert not json.loads(result)["ok"] and "secret" not in result
    kb.vector_db.search.return_value.append(Document(content="visible", content_id=ident))
    result = tools.search_knowledge_content(_ctx(), "query")
    assert json.loads(result)["incomplete"] and "visible" in result and "secret" not in result
    assert "list_content" in tools.refresh_content(_ctx(), ["missing"])


def test_no_management_access_to_unscoped_vectors():
    from agno.vectordb.lightrag import LightRag

    kb, _ = _make_kb()
    kb.vector_db = LightRag()
    with pytest.raises(ValueError, match="LightRAG"):
        _make_toolkit(kb, scope="user")
    assert "search_knowledge_content" not in _make_toolkit(kb).functions


def test_budget_charges_only_selected_pages_and_clamps_the_next_request():
    from agno.knowledge import IngestionReport

    kb, _ = _make_kb()
    tools, ctx = _make_toolkit(kb, max_pages=2), _ctx()
    kb.ingest = MagicMock(
        side_effect=[
            RuntimeError("discovery unavailable"),
            IngestionReport(),
            IngestionReport(selected=[PAGE_A], failed={PAGE_A: "fetch failed"}),
            IngestionReport(selected=[PAGE_B], indexed=[PAGE_B]),
        ]
    )
    assert not json.loads(tools.ingest_url(ctx, SITE_URL))["ok"]
    assert json.loads(tools.ingest_url(ctx, SITE_URL))["ok"]
    assert not json.loads(tools.ingest_url(ctx, SITE_URL))["ok"]
    assert "remaining budget of 1" in tools.ingest_pages(ctx, [PAGE_A, PAGE_B])
    assert json.loads(tools.ingest_url(ctx, SITE_URL))["ok"]
    assert kb.ingest.call_args.kwargs["max_pages"] == 1
    assert "budget" in tools.ingest_pages(ctx, [PAGE_A])


def test_refresh_report_samples_each_outcome():
    from agno.knowledge import IngestionReport

    kb, _ = _make_kb()
    urls = [f"{SITE_URL}/{index}" for index in range(2000)]
    kb.refresh = MagicMock(
        return_value=IngestionReport(
            sources=urls, selected=urls, skipped=urls[:-50], failed=dict.fromkeys(urls[-50:], "failed")
        )
    )
    result = json.loads(_make_toolkit(kb).refresh_knowledge(_ctx()))
    assert not result["ok"] and result["failed_count"] == 50 and result["skipped_count"] == 1950
    assert all(len(result[key]) == 25 for key in ("sources", "selected", "skipped", "failed"))


def test_light_rag_sync_uploads(tmp_path):
    from agno.vectordb.lightrag import LightRag

    kb, _ = _make_kb()
    kb.vector_db = LightRag()
    kb.vector_db.insert_file_bytes = AsyncMock(return_value="uploaded")
    tools = _make_toolkit(kb)
    path = tmp_path / "notes.txt"
    path.write_text("upload")
    assert json.loads(tools.ingest_text(_ctx(), "intro", "hello"))["ok"]
    assert json.loads(tools.ingest_path(_ctx(), str(path)))["ok"]
    assert kb.vector_db.insert_file_bytes.await_count == 2


def test_reject_same_name_on_shared_vector_store():
    first, _ = _make_kb()
    second, _ = _make_kb(collection_id="second")
    second.vector_db = first.vector_db
    with pytest.raises(ValueError, match="distinct names"):
        KnowledgeManagementTools([first, second])


@pytest.mark.asyncio
async def test_parallel_url_calls_share_remaining_budget():
    from agno.knowledge import IngestionReport

    kb, _ = _make_kb()
    limits = []

    async def ingest(url, max_pages, **kwargs):
        limits.append(max_pages)
        await asyncio.sleep(0)
        return IngestionReport(selected=[url], indexed=[url])

    kb.aingest = ingest
    tools, ctx = _make_toolkit(kb, max_pages=2), _ctx()
    results = await asyncio.gather(tools.aingest_url(ctx, PAGE_A), tools.aingest_url(ctx, PAGE_B))
    assert all(json.loads(result)["ok"] for result in results)
    assert limits == [2, 1]
    assert "budget" in await tools.aingest_url(ctx, SITE_URL)


def test_inventory_shows_each_collections_remaining_page_budget():
    from agno.knowledge import IngestionReport

    first, _ = _make_kb()
    second, _ = _make_kb(collection_id="second")
    tools = KnowledgeManagementTools([first, second], max_pages=5)
    ctx = _ctx()
    bases = json.loads(tools.list_knowledge_bases(ctx))["knowledge_bases"]
    assert all(b["max_pages"] == b["remaining_pages"] == 5 for b in bases)
    first.ingest = MagicMock(return_value=IngestionReport(selected=[PAGE_A], indexed=[PAGE_A]))
    assert json.loads(tools.ingest_pages(ctx, [PAGE_A], bases[0]["id"]))["ok"]
    bases = json.loads(tools.list_knowledge_bases(ctx))["knowledge_bases"]
    assert [b["remaining_pages"] for b in bases] == [4, 5]


def test_inventory_shows_budget_when_only_ingest_url_is_enabled():
    from agno.knowledge import IngestionReport

    kb, _ = _make_kb()
    tools = KnowledgeManagementTools(kb, max_pages=3, exclude_tools=["ingest_pages"])
    ctx = _ctx()
    kb.ingest = MagicMock(return_value=IngestionReport(selected=[PAGE_A], indexed=[PAGE_A]))
    assert json.loads(tools.ingest_url(ctx, SITE_URL))["ok"]
    base = json.loads(tools.list_knowledge_bases(ctx))["knowledge_bases"][0]
    assert "ingest_url" in base["capabilities"] and "ingest_pages" not in base["capabilities"]
    assert (base["max_pages"], base["remaining_pages"]) == (3, 2)
