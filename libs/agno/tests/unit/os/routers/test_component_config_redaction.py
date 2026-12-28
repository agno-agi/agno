"""All component config responses and new versions carry database references only."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agno.db.base import ComponentType
from agno.db.sqlite import SqliteDb
from agno.os.routers.components import get_components_router
from agno.os.settings import AgnoAPISettings

CONNECTION_KEYS = ("db_url", "db_file", "db_schema", "password", "username", "host", "port")


@pytest.fixture
def db(tmp_path):
    return SqliteDb(id="redact-db", db_file=str(tmp_path / "redact.db"))


@pytest.fixture
def published(db):
    db.create_component_with_config(
        component_id="alice-agent",
        component_type=ComponentType.AGENT,
        name="alice-agent",
        config={
            "name": "alice-agent",
            "db": {
                "id": "prod",
                "type": "postgres",
                "db_url": "postgresql+psycopg://user:hunter2@prod-host/agno",
                "db_schema": "ai",
                "password": "hunter2",
                "session_table": "alice_sessions",
            },
        },
        stage="published",
        user_id="alice",
    )
    return "alice-agent"


def _client(db, user_id):
    app = FastAPI()

    @app.middleware("http")
    async def _scope(request, call_next):
        request.state.user_isolation_enabled = True
        request.state.user_id = user_id
        request.state.scopes = []
        return await call_next(request)

    app.include_router(get_components_router(os_db=db, settings=AgnoAPISettings()))
    return TestClient(app)


def _unscoped_write_client(db, user_id):
    """Authenticated, but user_isolation off: writes are unscoped."""
    app = FastAPI()

    @app.middleware("http")
    async def _scope(request, call_next):
        request.state.user_isolation_enabled = False
        request.state.user_id = user_id
        request.state.scopes = []
        return await call_next(request)

    app.include_router(get_components_router(os_db=db, settings=AgnoAPISettings()))
    return TestClient(app)


ROUTES = [
    "/components/alice-agent/configs",
    "/components/alice-agent/configs/current",
    "/components/alice-agent/configs/1",
]


class TestANonOwnerReadsTheComponentButNotTheConnection:
    @pytest.mark.parametrize("route", ROUTES)
    def test_the_connection_fields_are_gone(self, db, published, route):
        r = _client(db, "bob").get(route)
        assert r.status_code == 200, (r.status_code, r.text)
        for key in CONNECTION_KEYS:
            assert key not in r.text, (key, r.text)

    @pytest.mark.parametrize("route", ROUTES)
    def test_the_component_is_still_usable(self, db, published, route):
        """Redaction removes the connection, not the component."""
        r = _client(db, "bob").get(route)
        body = r.json()
        config = (body[0] if isinstance(body, list) else body)["config"]
        assert config["name"] == "alice-agent"
        assert config["db"]["id"] == "prod"
        assert config["db"]["type"] == "postgres"
        assert config["db"]["session_table"] == "alice_sessions"


class TestOwnerAndAdminReadReferences:
    @pytest.mark.parametrize("route", ROUTES)
    def test_the_owner_sees_only_the_reference(self, db, published, route):
        r = _client(db, "alice").get(route)
        assert r.status_code == 200, (r.status_code, r.text)
        assert "hunter2" not in r.text

    @pytest.mark.parametrize("route", ROUTES)
    def test_an_unscoped_caller_sees_only_the_reference(self, db, published, route):
        app = FastAPI()
        app.include_router(get_components_router(os_db=db, settings=AgnoAPISettings()))
        r = TestClient(app).get(route)
        assert r.status_code == 200, (r.status_code, r.text)
        assert "hunter2" not in r.text


class TestNestedBlocksAreRedactedToo:
    def test_a_member_config_cannot_smuggle_the_connection_out(self, db):
        db.create_component_with_config(
            component_id="alice-team",
            component_type=ComponentType.TEAM,
            name="alice-team",
            config={
                "name": "alice-team",
                "members": [{"name": "m1", "db": {"id": "prod", "type": "postgres", "db_url": "postgresql://s3cret"}}],
            },
            stage="published",
            user_id="alice",
        )
        r = _client(db, "bob").get("/components/alice-team/configs/current")
        assert r.status_code == 200, (r.status_code, r.text)
        assert "s3cret" not in r.text
        assert r.json()["config"]["members"][0]["db"]["id"] == "prod"


class TestConfigEditsKeepReferences:
    @pytest.fixture
    def shared(self, db):
        db.create_component_with_config(
            component_id="shared-agent",
            component_type=ComponentType.AGENT,
            name="shared-agent",
            config={
                "name": "shared-agent",
                "db": {"id": "prod", "type": "postgres", "db_url": "postgresql://user:hunter2@h/db"},
            },
            stage="published",
        )
        return "shared-agent"

    @pytest.mark.parametrize("route", ["/components/shared-agent/configs", "/components/shared-agent/configs/current"])
    def test_a_scoped_caller_cannot_write_a_shared_row_so_it_reads_redacted(self, db, shared, route):
        client = _client(db, "bob")
        assert "hunter2" not in client.get(route).text
        # The other half of the rule, in the same test: this caller really is
        # refused the write, so nothing was taken away from it.
        config = client.get("/components/shared-agent/configs/current").json()["config"]
        assert client.post("/components/shared-agent/configs", json={"config": config}).status_code == 403

    def test_an_unscoped_caller_can_edit_a_reference(self, db, shared):
        client = _unscoped_write_client(db, "bob")
        config = client.get("/components/shared-agent/configs/current").json()["config"]
        assert config["db"] == {"id": "prod", "type": "postgres"}
        config["name"] = "renamed"
        assert client.post("/components/shared-agent/configs", json={"config": config}).status_code == 201
        stored = db.get_config("shared-agent", version=2)["config"]
        assert stored["db"] == {"id": "prod", "type": "postgres"}

    def test_another_owners_component_is_still_redacted(self, db, published):
        r = _client(db, "bob").get(f"/components/{published}/configs/current")
        assert r.status_code == 200
        assert "hunter2" not in r.text


class TestAnUnscopedCallerRoundTripsAnotherOwnersConfig:
    @pytest.fixture
    def alice_team(self, db):
        db.create_component_with_config(
            component_id="alice-team",
            component_type=ComponentType.TEAM,
            name="alice-team",
            config={
                "name": "alice-team",
                "db": {"id": "prod", "type": "postgres", "db_url": "postgresql://u:hunter2@h/agno"},
                "members": [
                    {"name": "m1", "db": {"id": "prod", "type": "postgres", "db_url": "postgresql://u:nested@h/agno"}}
                ],
            },
            stage="published",
            user_id="alice",
        )
        return "alice-team"

    def test_the_stored_references_survive_the_round_trip(self, db, alice_team):
        client = _unscoped_write_client(db, "bob")
        config = client.get(f"/components/{alice_team}/configs/current").json()["config"]
        config["name"] = "renamed by bob"
        assert client.post(f"/components/{alice_team}/configs", json={"config": config}).status_code == 201

        stored = db.get_config(alice_team, version=2)["config"]
        assert stored["db"] == stored["members"][0]["db"] == {"id": "prod", "type": "postgres"}


@pytest.mark.parametrize("route", ROUTES)
def test_legacy_connection_in_storage_is_hidden_even_from_owner(monkeypatch, db, published, route):
    legacy = {
        "db": {"type": "postgres", "id": "prod", "db_url": "postgresql://user:secret@host/db?sslpassword=token"},
        "members": [{"db": {"type": "clickhouse", "id": "other", "password": "nested-secret"}}],
    }
    row = {**db.get_config(published), "config": legacy}
    monkeypatch.setattr(db, "get_config", lambda *args, **kwargs: row)
    monkeypatch.setattr(db, "list_configs", lambda *args, **kwargs: [row])
    response = _client(db, "alice").get(route)
    assert response.status_code == 200
    assert "secret" not in response.text and "token" not in response.text
    assert legacy["members"][0]["db"]["password"] == "nested-secret"


def test_registry_reference_survives_api_create_edit_and_restart(db):
    from agno.agent import Agent
    from agno.db.postgres import PostgresDb
    from agno.registry import Registry

    runtime = PostgresDb(
        id="runtime", db_url="postgres://u:secret@host/db?sslpassword=query-secret", db_schema="tenant"
    )
    app = FastAPI()
    app.include_router(get_components_router(os_db=db, registry=Registry(dbs=[runtime]), settings=AgnoAPISettings()))
    client = TestClient(app)
    db_config = {"id": "runtime", "db_url": "postgres://u:client-secret@other/db", "session_table": "mine"}
    payload = {"component_id": "created", "name": "created", "component_type": "agent", "config": {"db": db_config}}
    response = client.post("/components", json=payload)
    assert response.status_code == 201, response.text
    assert "secret" not in str(db.get_config("created"))
    response = client.post("/components/created/configs", json={"config": {"db": db_config}, "stage": "draft"})
    assert response.status_code == 201, response.text
    assert "secret" not in response.text
    version = response.json()["version"]
    response = client.patch(f"/components/created/configs/{version}", json={"config": {"db": db_config}})
    assert response.status_code == 200, response.text
    assert "secret" not in response.text
    stored = db.get_config("created", version=version)["config"]
    assert "secret" not in str(stored) and stored["db"]["db_schema"] == "tenant"
    rotated = PostgresDb(id="runtime", db_url="postgresql://u:rotated@host/db", db_schema="tenant")
    agent = Agent.load("created", version=version, db=db, registry=Registry(dbs=[rotated]), strict=True)
    assert agent.db.db_engine is rotated.db_engine
    assert agent.db.session_table_name == "mine"


def test_raw_connection_without_id_cannot_be_persisted_by_api(db, published):
    client = _client(db, "alice")
    response = client.post(
        f"/components/{published}/configs",
        json={"config": {"db": {"type": "postgres", "db_url": "postgresql://u:secret@h/db"}}},
    )
    assert response.status_code == 400
    assert "secret" not in response.text


def test_catalog_filters_both_writes_without_changing_schema_or_input(db):
    config = {
        "db": {"id": "runtime", "type": "postgres", "db_url": "postgresql://u:secret@h/db?sslpassword=secret"},
        "output_schema": {"properties": {"db": {"anyOf": [{"type": "string"}, {"type": "null"}]}}},
        "session_state": {"db": {"count": 3}},
        "metadata": {"db": {"id": "runtime", "token": "secret"}},
    }
    db.create_component_with_config(
        component_id="x",
        component_type=ComponentType.AGENT,
        name="x",
        config=config,
        metadata=config["metadata"],
        stage="draft",
    )
    db.upsert_config(component_id="x", config=config, version=1, stage="draft")
    stored = db.get_config("x", version=1)["config"]
    assert "secret" not in str(stored)
    assert stored["output_schema"] == config["output_schema"]
    assert stored["session_state"] == config["session_state"]
    assert db.get_component("x")["metadata"] == {"db": {"id": "runtime"}}
    db.upsert_component(component_id="x", component_type=ComponentType.AGENT, name="x", metadata=config["metadata"])
    assert "secret" not in str(db.get_component("x"))
    assert "secret" in config["db"]["db_url"]


def test_metadata_redaction_in_component_exports_and_legacy_responses():
    from sqlalchemy.engine import URL

    from agno.agent import Agent
    from agno.os.schema import ComponentResponse

    metadata = {
        "db_url": URL.create("postgresql", password="secret"),
        "nested": [{"db": "host=local password=secret"}, {"db": {"connection_string": "secret"}}],
        "label": "keep",
    }
    exported = Agent(metadata=metadata).to_dict()
    response = ComponentResponse(component_id="x", component_type=ComponentType.AGENT, created_at=1, metadata=metadata)
    assert "secret" not in str(exported)
    assert "secret" not in response.model_dump_json()
    assert response.metadata["label"] == exported["metadata"]["label"] == "keep"
    assert metadata["db_url"].password == "secret"
