"""The SDK, AgentOS and knowledge tools share one collection ID."""

import json
from dataclasses import asdict, replace
from unittest.mock import MagicMock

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


def test_generated_ids_match_existing_agentos_catalog(db):
    # Fixed values from the previous AgentOS config, independent of the current resolver.
    assert Knowledge(db=db).id == "309b7316-c6a2-7b90-d1c5-e3cdaacdad34"
    assert Knowledge(contents_db=db, name="Notes").id == "ebc55a38-fe1b-5969-f5fb-c722383a53ac"
    docs = DocsKnowledge(
        name="Agno Docs",
        db=db,
        url="https://docs.agno.com",
        namespace="agno-docs",
        files_table="docs_files",
        vectors_table="docs_knowledge",
    )
    assert docs.id == "81ab8320-a685-a744-a09b-1f3423910678"
    assert docs.page_store.namespace == "agno-docs"
    assert docs.page_store.backend.table_name == "docs_files"
    assert docs.vector_db.table_name == "docs_knowledge"
    assert WebsiteKnowledge(name="Website", db=db, url="https://agno.com").id == "995df60e-a509-a7a4-0a7e-f05721ee682b"


def test_generated_id_uses_current_catalog_and_explicit_id_is_stable(db):
    generated = Knowledge()
    explicit = Knowledge(id="notes")
    with pytest.raises(ValueError, match="db="):
        _ = generated.id
    assert explicit.id == "notes"
    assert Knowledge(**asdict(explicit)).id == "notes"
    assert replace(explicit, name="New").id == "notes"
    assert replace(explicit, id="updated").id == "updated"
    generated.content_db = explicit.db = db
    generated.name = explicit.name = "Notes"
    assert generated.id == "ebc55a38-fe1b-5969-f5fb-c722383a53ac"
    assert replace(generated, name="New").id != generated.id
    assert explicit.id == "notes"
    assert replace(explicit, id=None).id == generated.id
    with pytest.raises(ValueError, match="db="):
        KnowledgeManagementTools(knowledge=Knowledge(id="without-db"))


@pytest.mark.parametrize("bad_id", ["", " ", "*", "a:b", "a/b", "..", "a\n", "a" * 129, 123])
def test_invalid_collection_ids(bad_id):
    with pytest.raises(ValueError, match="id"):
        Knowledge(id=bad_id)


def test_shared_database_uses_public_ids_everywhere(db):
    docs = DocsKnowledge(id="agno-docs", name="Docs", db=db, url="https://docs.agno.com")
    web = WebsiteKnowledge(id="site", name="Website", db=db, url="https://agno.com")
    notes = Knowledge(id="notes", name="Notes", db=db)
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


def test_explicit_id_keeps_management_jobs_bound_to_their_catalog(db):
    from agno.os.services.knowledge import _target

    before = Knowledge(id="manual", name="Manual", db=db)
    other = Knowledge(id="manual", name="Other", db=db)
    assert _target(before) != _target(other)
    assert _target(Knowledge(name="Manual", db=db)) == "ordinary"
