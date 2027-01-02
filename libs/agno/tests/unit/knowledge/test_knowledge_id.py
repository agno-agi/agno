"""The SDK, AgentOS and knowledge tools share one collection ID."""

import json
from dataclasses import asdict, replace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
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
    with pytest.raises(ValueError, match="db="):
        _ = Knowledge().id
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


@pytest.mark.parametrize("name", ["*", "a:b", "a/b", "..", "a" * 129])
def test_unsafe_generated_ids_require_an_explicit_id(name):
    with pytest.raises(ValueError, match="id explicitly"):
        _ = Knowledge(name=name).id
    assert Knowledge(name=name, id="safe").id == "safe"


def test_normalized_names_collide_across_catalogs(db):
    docs = DocsKnowledge(name="Agno Docs", db=db, url="https://docs.agno.com")
    other = PostgresDb(id="other", db_engine=db.db_engine)
    notes = Knowledge(name="AGNO_Docs", db=other)
    assert docs.id == notes.id == "agno-docs"
    with pytest.raises(ValueError, match="Duplicate knowledge ID 'agno-docs'.*explicit"):
        AgentOS(knowledge=[docs, notes], telemetry=False)
    with pytest.raises(ValueError, match="Duplicate knowledge ID 'agno-docs'.*explicit"):
        KnowledgeManagementTools(knowledge=[docs, notes])
    notes = replace(notes, id="notes")
    assert get_knowledge_instance([docs, notes], knowledge_id=notes.id) is notes


def test_managed_collections_with_distinct_ids_still_need_distinct_namespaces(db):
    first = DocsKnowledge(name="Docs", id="first", db=db, url="https://docs.agno.com", namespace="shared")
    other = WebsiteKnowledge(name="Site", id="second", db=db, url="https://agno.com", namespace="shared")
    with pytest.raises(ValueError, match="Duplicate knowledge namespace"):
        AgentOS(knowledge=[first, other], telemetry=False)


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
    with pytest.raises(ValueError, match="Duplicate knowledge ID"):
        AgentOS(knowledge=[first, shadow], telemetry=False)
    with pytest.raises(ValueError, match="Duplicate knowledge ID"):
        KnowledgeManagementTools(knowledge=[first, shadow])
    with pytest.raises(ValueError, match="Duplicate knowledge instances"):
        AgentOS(knowledge=[first, Knowledge(id="second", name=first.name, db=db)], telemetry=False)


def test_remote_collection_keeps_local_catalog_id():
    client = MagicMock()
    db = RemoteDb(id="main", client=client, knowledge_table_name="catalog")
    proxy = RemoteKnowledge(client=client, contents_db=db, knowledge_id="upstream")
    local_id = "309b7316-c6a2-7b90-d1c5-e3cdaacdad34"
    assert get_knowledge_instance([proxy], knowledge_id=local_id) is proxy
    assert proxy.knowledge_id == "upstream"


def test_failed_resync_preserves_the_original_refresh_target(db):
    from agno.os.routers.knowledge.refresh import _inventory

    docs = DocsKnowledge(id="docs", name="Docs", db=db, url="https://docs.agno.com")
    site = WebsiteKnowledge(id="docs", name="Site", db=db, url="https://agno.com")
    os = AgentOS(knowledge=[docs], telemetry=False)
    app = os.get_app()
    os.knowledge = [docs, site]
    with pytest.raises(ValueError, match="Duplicate knowledge ID"):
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
    from fastapi.testclient import TestClient

    kb = Knowledge(name="Manual", db=db)
    kb.aremove_all_content = AsyncMock()
    client = TestClient(AgentOS(knowledge=[kb], telemetry=False).get_app())
    for params in ({"knowledge_id": ""}, {"knowledge_id": "", "db_id": db.id}, {"db_id": ""}):
        assert client.delete("/knowledge/content", params=params).status_code == 404
    kb.aremove_all_content.assert_not_awaited()


def test_distinct_ids_cannot_share_catalog_identity(db):
    first = Knowledge(id="first", name="Manual", db=db)
    second = Knowledge(id="second", name="Manual", db=db)
    with pytest.raises(ValueError, match="Duplicate knowledge instances"):
        KnowledgeManagementTools(knowledge=[first, second])

    second.name = "Other"
    tools = KnowledgeManagementTools(knowledge=[first, first, second])
    assert tools._resolve(first.id, "get_knowledge_status") is first
    second.name = first.name
    with pytest.raises(ValueError, match="Duplicate knowledge instances"):
        tools._resolve(second.id, "get_knowledge_status")
    with pytest.raises(HTTPException) as error:
        get_knowledge_instance([first, second], knowledge_id=first.id)
    assert error.value.status_code == 409


def test_config_cannot_shadow_a_registered_collection(db):
    kb = Knowledge(id="docs", name="Current", db=db)
    stale = KnowledgeInstanceConfig(id="docs", name="Old", table="old_table", db_id="retired")
    config = AgentOSConfig(knowledge=KnowledgeConfig(knowledge_instances=[stale]))
    server = AgentOS(knowledge=[kb], config=config, telemetry=False)
    (entry,) = server._get_knowledge_config().knowledge_instances
    assert (entry.id, entry.name, entry.db_id, entry.table) == ("docs", "Current", "main", "catalog")
    assert stale.db_id == "retired"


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
