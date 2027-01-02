"""AgentOS prepares registered page storage before serving requests."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge, Knowledge, WebsiteKnowledge
from agno.os import AgentOS
from agno.registry import Registry
from agno.remote.base import RemoteDb, RemoteKnowledge
from agno.team import Team


@pytest.fixture
def db(monkeypatch):
    db = PostgresDb(db_url="postgresql+psycopg://localhost/offline")
    monkeypatch.setattr(db, "_create_all_tables", Mock())
    return db


def test_shared_collection_once_per_startup(db):
    docs = DocsKnowledge(db=db, url="https://docs.example.org")
    docs.asetup = AsyncMock()
    docs.arefresh = AsyncMock()
    docs.refresh = Mock()
    agent = Agent(id="docs", knowledge=docs)
    team = Team(id="support", members=[agent], knowledge=docs)
    app = AgentOS(
        agents=[agent], teams=[team], knowledge=[docs], registry=Registry(knowledge=[docs]), telemetry=False
    ).get_app()

    docs.asetup.assert_not_called()
    with TestClient(app):
        db._create_all_tables.assert_called_once()
        docs.asetup.assert_awaited_once_with()
    with TestClient(app):
        assert docs.asetup.await_count == 2
    docs.arefresh.assert_not_called()
    docs.refresh.assert_not_called()


def test_registered_page_stores_only(db):
    site = WebsiteKnowledge(db=db, url="https://example.org")
    docs = DocsKnowledge(db=db, url="https://docs.example.org")
    pages = Knowledge(name="Pages", db=db, page_store=docs.page_store, vector_db=docs.vector_db)
    ordinary = Knowledge(name="Other", db=db)
    remote = RemoteKnowledge(client=Mock(), contents_db=RemoteDb(id="remote", client=Mock()))
    site.asetup = AsyncMock()
    pages.asetup = AsyncMock()
    ordinary.asetup = AsyncMock()
    remote.asetup = AsyncMock()

    app = AgentOS(
        agents=[Agent(id="site", knowledge=site)],
        knowledge=[ordinary, remote],
        registry=Registry(knowledge=[pages]),
        telemetry=False,
    ).get_app()
    with TestClient(app):
        site.asetup.assert_awaited_once_with()
        pages.asetup.assert_awaited_once_with()
        ordinary.asetup.assert_not_called()
        remote.asetup.assert_not_called()


def test_custom_and_base_app_lifespans(db):
    docs = DocsKnowledge(db=db, url="https://docs.example.org")
    events = []
    docs.asetup = AsyncMock(side_effect=lambda: events.append("setup"))

    @asynccontextmanager
    async def custom(app, agent_os):
        assert agent_os.knowledge == [docs]
        events.append("custom")
        yield
        events.append("custom closed")

    @asynccontextmanager
    async def base(app):
        events.append("base")
        yield
        events.append("base closed")

    app = AgentOS(knowledge=[docs], lifespan=custom, base_app=FastAPI(lifespan=base), telemetry=False).get_app()
    with TestClient(app):
        assert events == ["custom", "base", "setup"]
    assert events == ["custom", "base", "setup", "base closed", "custom closed"]


def test_setup_failure_aborts_startup_and_can_retry(db, monkeypatch):
    docs = DocsKnowledge(name="Guide", db=db, url="https://docs.example.org")
    docs.asetup = AsyncMock(side_effect=[ValueError("incompatible schema"), None])
    close = Mock()
    monkeypatch.setattr(db, "close", close)
    drain = AsyncMock()
    monkeypatch.setattr("agno.os.app._drain_cancel_persist_tasks", drain)
    app = AgentOS(knowledge=[docs], telemetry=False).get_app()

    with pytest.raises(ValueError, match="incompatible schema"), TestClient(app):
        pytest.fail("started with invalid storage")
    close.assert_called_once()
    drain.assert_not_awaited()
    with TestClient(app):
        assert docs.asetup.await_count == 2
    drain.assert_awaited_once()


def test_auto_provision_opt_out(db):
    docs = DocsKnowledge(db=db, url="https://docs.example.org")
    docs.asetup = AsyncMock()
    app = AgentOS(knowledge=[docs], auto_provision_dbs=False, telemetry=False).get_app()
    with TestClient(app):
        db._create_all_tables.assert_not_called()
        docs.asetup.assert_not_called()


@pytest.mark.parametrize("fail_in_custom", [True, False])
def test_setup_failure_closes_collection_prepared_by_custom_lifespan(db, fail_in_custom):
    first = DocsKnowledge(db=db, url="https://first.example.org")
    second = DocsKnowledge(db=db, url="https://second.example.org")
    first.asetup = AsyncMock(side_effect=ValueError("incompatible schema"))

    @asynccontextmanager
    async def prepare(app):
        second._page_engine = Mock()
        if fail_in_custom:
            await first.asetup()
        yield

    app = AgentOS(knowledge=[first, second], lifespan=prepare, telemetry=False).get_app()
    with pytest.raises(ValueError, match="incompatible schema"), TestClient(app):
        pytest.fail("started with invalid storage")
    second._page_engine.dispose.assert_called_once()


def test_shutdown_closes_lazy_page_pools_across_resync(db):
    first = DocsKnowledge(db=db, url="https://first.example.org")
    second = DocsKnowledge(db=db, url="https://second.example.org")
    third = DocsKnowledge(db=db, url="https://third.example.org")
    server = AgentOS(knowledge=[first], auto_provision_dbs=False, telemetry=False)
    app = server.get_app()
    with TestClient(app):
        first._page_engine = Mock()
        server.knowledge = [second]
        server.resync(app)
        second._page_engine = Mock()
        server.knowledge = [third]
        server.resync(app)
        third._page_engine = Mock()
    first._page_engine.dispose.assert_called_once()
    second._page_engine.dispose.assert_called_once()
    third._page_engine.dispose.assert_called_once()
