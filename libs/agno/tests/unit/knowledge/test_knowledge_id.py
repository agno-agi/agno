"""The SDK, AgentOS and knowledge tools share one collection ID."""

import json
from dataclasses import asdict, replace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge, Knowledge, WebsiteKnowledge
from agno.os import AgentOS
from agno.os.config import AgentOSConfig, KnowledgeConfig, KnowledgeInstanceConfig
from agno.os.utils import get_knowledge_instance
from agno.remote.base import RemoteDb, RemoteKnowledge
from agno.run import RunContext
from agno.tools.knowledge import KnowledgeManagementTools


@pytest.fixture
def db():
    db = PostgresDb(id="main", knowledge_table="catalog", db_url="postgresql+psycopg://localhost/offline")
    event.listen(db.db_engine, "do_connect", lambda *args: pytest.fail("ID resolution opened a connection"))
    return db


def test_generated_ids_use_names_and_preserve_unnamed_catalog_ids(db):
    # Unnamed ordinary collections keep their previous AgentOS catalog ID.
    assert Knowledge(db=db).id == "309b7316-c6a2-7b90-d1c5-e3cdaacdad34"
    assert Knowledge(contents_db=db, name="Notes").id == "notes"
    docs = DocsKnowledge(
        name="Agno Docs",
        db=db,
        url="https://docs.agno.com",
        namespace="agno-docs",
        files_table="docs_files",
        vectors_table="docs_knowledge",
    )
    assert docs.id == "agno-docs"
    assert docs.page_store.namespace == "agno-docs"
    assert docs.page_store.backend.table_name == "docs_files"
    assert docs.vector_db.table_name == "docs_knowledge"
    assert WebsiteKnowledge(name="Website", db=db, url="https://agno.com").id == "website"


def test_generated_id_uses_current_name_and_explicit_id_is_stable(db):
    assert getattr(Knowledge(), "id", None) is None
    generated = Knowledge(name="Agno Docs")
    explicit = Knowledge(id="pinned")
    assert generated.id == "agno-docs"
    assert explicit.id == "pinned"
    assert Knowledge(**asdict(explicit)).id == "pinned"
    assert replace(explicit, name="New").id == "pinned"
    assert replace(explicit, id="updated").id == "updated"
    generated.content_db = explicit.db = db
    assert generated.id == "agno-docs"
    generated.name = explicit.name = "Notes"
    assert generated.id == "notes"
    assert replace(generated, name="New").id == "new"
    assert explicit.id == "pinned"
    assert replace(explicit, id=None).id == generated.id
    with pytest.raises(ValueError, match="db="):
        KnowledgeManagementTools(knowledge=Knowledge(id="without-db"))


@pytest.mark.parametrize(
    "name", ["*", "Docs: API", "docs/api", "..", "a" * 129, "Docs (v2)", "Q&A", "Café docs", "_internal"]
)
def test_unsafe_names_keep_their_catalog_id(db, name):
    from agno.agent import Agent
    from agno.knowledge.utils import _generate_knowledge_id

    assert Knowledge(name=name).id is None
    assert Knowledge(name=name, id="safe").id == "safe"
    kb = Knowledge(name=name, db=db)
    assert kb.id == _generate_knowledge_id(name, db.id, db.knowledge_table_name)
    agent = Agent(name="Reader", knowledge=kb, telemetry=False)
    server = AgentOS(agents=[agent], telemetry=False)
    assert server._get_knowledge_config().knowledge_instances[0].id == kb.id


@pytest.mark.parametrize("cls", [DocsKnowledge, WebsiteKnowledge])
@pytest.mark.parametrize("seed", ["agno docs", "docs:api", "*"])
def test_legacy_site_id_keeps_storage_without_exposing_unsafe_scopes(db, cls, seed):
    import hashlib

    site = cls(id=seed, name="Agno Docs", db=db, url="https://docs.agno.com")
    key = hashlib.sha256(seed.encode()).hexdigest()[:32]
    assert site.id == "agno-docs"
    assert site.page_store.namespace == f"{site._prefix}-{key}"
    assert site.vector_db.table_name == f"{site._prefix}_{key}"


def test_source_listing_handles_names_matching_fixed_routes(db):
    entries = [Knowledge(name=name, db=db) for name in ("Content", "Refresh", "Manual")]
    client = TestClient(AgentOS(knowledge=entries, telemetry=False).get_app())
    for kb in entries:
        response = client.get(f"/knowledge/{kb.id}/sources")
        assert response.status_code == 200
        assert response.json() == []


def test_normalized_names_collide_across_catalogs(db):
    docs = DocsKnowledge(name="Agno Docs", db=db, url="https://docs.agno.com")
    other = PostgresDb(id="other", db_engine=db.db_engine)
    notes = Knowledge(name="AGNO_Docs", db=other)
    assert docs.id == notes.id == "agno-docs"
    server = AgentOS(knowledge=[docs, notes], telemetry=False)
    app = server.get_app()
    client = TestClient(app)
    assert client.get("/config").json()["knowledge"]["knowledge_instances"] == []
    for response in (client.get("/knowledge/config"), client.post("/knowledge/refresh")):
        assert response.status_code == 409
        detail = response.json()["detail"]
        assert "Agno Docs" not in detail and "AGNO_Docs" not in detail and "server logs" in detail
    assert not KnowledgeManagementTools(knowledge=[docs, notes]).functions
    manual = Knowledge(name="Manual", db=db)
    tools = KnowledgeManagementTools(knowledge=[docs, notes, manual])
    assert tools._resolve("manual", "list_content") is manual
    for key in (None, docs.id):
        with pytest.raises(ValueError, match="Choose a knowledge_id"):
            tools._resolve(key, "list_content")
    notes = replace(notes, id="notes")
    server.knowledge = [docs, notes]
    server.resync(app)
    assert get_knowledge_instance(server.knowledge_instances, knowledge_id=notes.id) is notes
    assert {item["id"] for item in client.get("/config").json()["knowledge"]["knowledge_instances"]} == {
        "notes",
        "agno-docs",
    }


def test_managed_collections_with_distinct_ids_still_need_distinct_namespaces(db):
    first = DocsKnowledge(name="Docs", id="first", db=db, url="https://docs.agno.com", namespace="shared")
    other = WebsiteKnowledge(name="Site", id="second", db=db, url="https://agno.com", namespace="shared")
    assert not KnowledgeManagementTools(knowledge=[first, other]).functions


@pytest.mark.parametrize("bad_id", ["", " ", "*", "a:b", "a/b", "..", "a\n", "a" * 129, 123])
def test_invalid_collection_ids(bad_id):
    with pytest.raises(ValueError, match="id"):
        Knowledge(id=bad_id)


def test_shared_database_uses_public_ids_everywhere(db):
    docs = DocsKnowledge(id="agno-docs", name="Docs", db=db, url="https://docs.agno.com")
    web = WebsiteKnowledge(id="site", name="Docs", db=db, url="https://agno.com")
    notes = Knowledge(name="Notes", db=db)
    entries = [docs, web, notes]
    assert [k.id for k in entries] == ["agno-docs", "site", "notes"]
    server = AgentOS(knowledge=entries, config=AgentOSConfig(knowledge=KnowledgeConfig()), telemetry=False)
    for _ in range(2):
        config = server._get_knowledge_config()
        assert [c.id for c in config.knowledge_instances] == [k.id for k in entries]
    tools = KnowledgeManagementTools(knowledge=entries)
    listed = json.loads(tools.list_knowledge_bases(RunContext(run_id="r", session_id="s")))
    assert [item["id"] for item in listed["knowledge_bases"]] == [k.id for k in entries]
    for k in entries:
        assert get_knowledge_instance(entries, knowledge_id=k.id) is k
        assert tools._resolve(k.id, "get_knowledge_status") is k
    for selector in (None, db.id):
        with pytest.raises(HTTPException) as exc:
            get_knowledge_instance(entries, db_id=selector)
        assert exc.value.status_code == 400
        assert all(k.id in exc.value.detail for k in entries)


def test_duplicate_ids_cannot_shadow_another_collection(db):
    first = Knowledge(db=db, name="Notes")
    other = PostgresDb(id="other", db_engine=db.db_engine)
    shadow = Knowledge(id=first.id, db=other, name="Other")
    server = AgentOS(knowledge=[first, shadow], telemetry=False)
    with pytest.raises(HTTPException) as error:
        get_knowledge_instance(server.knowledge_instances, knowledge_id=first.id)
    assert error.value.status_code == 409
    assert not KnowledgeManagementTools(knowledge=[first, shadow]).functions
    assert not KnowledgeManagementTools(knowledge=[first, Knowledge(id="second", name=first.name, db=db)]).functions


def test_remote_collection_keeps_local_catalog_id():
    client = MagicMock()
    db = RemoteDb(id="main", client=client, knowledge_table_name="catalog")
    proxy = RemoteKnowledge(client=client, contents_db=db, knowledge_id="upstream")
    local_id = "309b7316-c6a2-7b90-d1c5-e3cdaacdad34"
    assert get_knowledge_instance([proxy], knowledge_id=local_id) is proxy
    assert proxy.knowledge_id == "upstream"


def test_resync_blocks_ambiguous_refresh_target_until_resolved(db):
    from agno.os.routers.knowledge.refresh import _inventory

    docs = DocsKnowledge(id="docs", name="Docs", db=db, url="https://docs.agno.com")
    site = WebsiteKnowledge(id="docs", name="Site", db=db, url="https://agno.com")
    os = AgentOS(knowledge=[docs], telemetry=False)
    app = os.get_app()
    os.knowledge = [docs, site]
    os.resync(app)
    with pytest.raises(HTTPException) as error:
        _inventory(os, "docs")
    assert error.value.status_code == 409
    os.knowledge = [docs]
    os.resync(app)
    assert _inventory(os)["docs"] is docs


def test_live_catalog_collision_cannot_redirect_a_refresh(db):
    from agno.os.routers.knowledge.refresh import _inventory

    docs = DocsKnowledge(name="Docs", db=db, url="https://docs.agno.com")
    site = WebsiteKnowledge(name="Site", db=db, url="https://agno.com")
    os = AgentOS(knowledge=[docs, site], telemetry=False)
    site.name = docs.name
    with pytest.raises(HTTPException) as exc:
        _inventory(os)
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException) as exc:
        get_knowledge_instance(os.knowledge_instances, knowledge_id=docs.id)
    assert exc.value.status_code == 409


def test_legacy_database_selector_rechecks_ids_across_databases(db):
    first = Knowledge(name="Agno Docs", db=db)
    other = Knowledge(name="Manual", db=PostgresDb(id="other", db_engine=db.db_engine))
    entries = [first, other]
    assert get_knowledge_instance(entries, db_id="other") is other
    other.name = "AGNO_Docs"
    with pytest.raises(HTTPException) as exc:
        get_knowledge_instance(entries, db_id="other")
    assert exc.value.status_code == 409


def test_empty_id_never_selects_the_default_collection(db):
    kb = Knowledge(name="Manual", db=db)
    kb.aremove_all_content = AsyncMock()
    client = TestClient(AgentOS(knowledge=[kb], telemetry=False).get_app())
    for params in ({"knowledge_id": ""}, {"knowledge_id": "", "db_id": db.id}, {"db_id": ""}):
        assert client.delete("/knowledge/content", params=params).status_code == 404
    kb.aremove_all_content.assert_not_awaited()


def test_distinct_ids_cannot_share_catalog_identity(db):
    first = Knowledge(id="first", name="Manual", db=db)
    second = Knowledge(id="second", name="Manual", db=db)
    assert not KnowledgeManagementTools(knowledge=[first, second]).functions

    second.name = "Other"
    tools = KnowledgeManagementTools(knowledge=[first, first, second])
    assert tools._resolve(first.id, "get_knowledge_status") is first
    second.name = first.name
    with pytest.raises(ValueError, match="Choose a knowledge_id"):
        tools._resolve(second.id, "get_knowledge_status")
    with pytest.raises(HTTPException) as error:
        get_knowledge_instance([first, second], knowledge_id=first.id)
    assert error.value.status_code == 409


def test_config_cannot_shadow_a_registered_collection(db):
    kb = Knowledge(id="docs", name="Current", db=db)
    stale = KnowledgeInstanceConfig(id="docs", name="Old", table="old_table", db_id="retired")
    obsolete = KnowledgeInstanceConfig(id="old-catalog-hash", name=kb.name, table="catalog", db_id=db.id)
    config = AgentOSConfig(knowledge=KnowledgeConfig(knowledge_instances=[stale, obsolete]))
    server = AgentOS(knowledge=[kb], config=config, telemetry=False)
    (entry,) = server._get_knowledge_config().knowledge_instances
    assert (entry.id, entry.name, entry.db_id, entry.table) == ("docs", "Current", "main", "catalog")
    assert stale.db_id == "retired"
    client = TestClient(server.get_app())
    entries = client.get("/config").json()["knowledge"]["knowledge_instances"]
    assert [item["id"] for item in entries] == ["docs"]
    assert client.get("/knowledge/config", params={"knowledge_id": obsolete.id}).status_code == 404


def test_management_jobs_stay_bound_to_their_catalog(db):
    from agno.os.services.knowledge import _target

    before = Knowledge(id="manual", name="Manual", db=db)
    other = Knowledge(id="manual", name="Other", db=db)
    assert _target(before) != _target(other)
    generated = Knowledge(name="Manual", db=db)
    moved = Knowledge(name="Manual", db=PostgresDb(id="other", db_engine=db.db_engine))
    assert generated.id == moved.id == before.id
    assert _target(generated) == _target(before)
    assert _target(generated) != _target(moved)


@pytest.mark.parametrize("unnamed_first", [False, True])
def test_unnamed_collection_can_share_catalog(db, unnamed_first):
    entries = [
        Knowledge(db=db, id="other"),
        Knowledge(db=db, name="Manual"),
        DocsKnowledge(name="Docs", db=db, url="https://docs.agno.com"),
    ]
    if not unnamed_first:
        entries.reverse()
    server = AgentOS(knowledge=entries, telemetry=False)
    assert {item.id for item in server._get_knowledge_config().knowledge_instances} == {"other", "manual", "docs"}
    tools = KnowledgeManagementTools(knowledge=entries)
    assert tools._resolve("other", "list_content").name is None


def test_lifespan_resync_with_existing_conflict_preserves_other_collections(tmp_path, monkeypatch):
    from contextlib import asynccontextmanager

    from agno.db.sqlite import SqliteDb

    db = SqliteDb(db_file=str(tmp_path / "docs.db"))
    docs = Knowledge(name="Docs", db=db)
    first, second = Knowledge(name="Payroll Notes", db=db), Knowledge(name="payroll_notes", db=db)
    errors = []
    monkeypatch.setattr("agno.os.app.log_error", errors.append)

    @asynccontextmanager
    async def lifespan(app, agent_os):
        agent_os.resync(app=app)
        yield

    server = AgentOS(knowledge=[first, docs, second], lifespan=lifespan, telemetry=False)
    with TestClient(server.get_app()) as client:
        entries = client.get("/config").json()["knowledge"]["knowledge_instances"]
        assert [item["id"] for item in entries] == ["docs"]
        assert client.get("/knowledge/content", params={"knowledge_id": "docs"}).status_code == 200
        response = client.get("/knowledge/content", params={"knowledge_id": first.id})
        assert response.status_code == 409
        assert "Payroll" not in response.text and "payroll" not in response.text
    assert sum("Duplicate knowledge ID" in message for message in errors) == 1


@pytest.mark.parametrize("ordinary_first", [True, False])
def test_catalog_conflicts_exclude_all_affected_sites_in_either_order(db, ordinary_first):
    entries = [
        Knowledge(id="ordinary", name="Docs", db=db),
        DocsKnowledge(id="public", name="Docs", db=db, url="https://docs.agno.com"),
        DocsKnowledge(id="internal", name="Docs", db=db, url="https://internal.agno.com"),
    ]
    if not ordinary_first:
        entries.reverse()
    server = AgentOS(knowledge=[*entries, Knowledge(name="Manual", db=db)], telemetry=False)
    assert [item.id for item in server._get_knowledge_config().knowledge_instances] == ["manual"]
    for kb in entries:
        with pytest.raises(HTTPException) as error:
            get_knowledge_instance(server.knowledge_instances, knowledge_id=kb.id)
        assert error.value.status_code == 409 and "catalog" not in error.value.detail
