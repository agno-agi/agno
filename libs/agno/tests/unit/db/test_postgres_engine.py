"""Engine configuration is validated without connecting to PostgreSQL."""

import json
from datetime import datetime
from unittest.mock import patch

import pytest
from sqlalchemy import event
from sqlalchemy.engine import URL, make_url

from agno.db.postgres import (
    AsyncPostgresDb,
    PostgresDb,
    create_async_postgres_engine,
    create_postgres_engine,
)


@pytest.fixture(params=[create_postgres_engine, create_async_postgres_engine])
def factory(request):
    return request.param


def sync_engine(engine):
    return getattr(engine, "sync_engine", engine)


def test_defaults_and_json_values(factory):
    engine = sync_engine(factory("postgresql://user:password@localhost/db"))
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.pool._pre_ping is True
    assert engine.pool._recycle == 3600
    encoded = engine.dialect._json_serializer({"created": datetime(2026, 1, 2)})
    assert json.loads(encoded) == {"created": "2026-01-02T00:00:00"}
    assert engine.pool.checkedout() == 0
    engine.dispose()


def test_overrides_preserve_other_defaults(factory):
    options = {"pool_pre_ping": False, "pool_recycle": 120, "pool_size": 2, "max_overflow": 0}
    engine = sync_engine(factory("postgres://user:password@localhost/db", **options))
    assert engine.pool._pre_ping is False
    assert engine.pool._recycle == 120
    assert engine.pool.size() == 2
    assert engine.pool._max_overflow == 0
    assert json.loads(engine.dialect._json_serializer({"value": 1})) == {"value": 1}
    engine.dispose()


def test_custom_serializer(factory):
    def serializer(value):
        return "custom"

    engine = sync_engine(factory("postgresql://user:password@localhost/db", json_serializer=serializer))
    assert engine.dialect._json_serializer is serializer
    engine.dispose()


def test_url_object_preserves_credentials_and_tls(factory):
    url = URL.create(
        "postgresql",
        username="user@name",
        password="p@ss:/?#%",
        host="localhost",
        database="db",
        query={"sslmode": "verify-full", "sslrootcert": "/path with spaces/ca.pem"},
    )
    engine = sync_engine(factory(url))
    assert url.drivername == "postgresql"
    assert engine.url.password == url.password
    assert engine.url.username == url.username
    assert engine.url.query == url.query
    _, params = engine.dialect.create_connect_args(engine.url)
    assert params["password"] == "p@ss:/?#%"
    assert params["sslrootcert"] == "/path with spaces/ca.pem"
    engine.dispose()


def driver_params(engine):
    captured = {}

    class StopBeforeNetwork(Exception):
        pass

    @event.listens_for(engine, "do_connect")
    def capture(dialect, record, args, params):
        captured.update(params)
        raise StopBeforeNetwork

    with pytest.raises(StopBeforeNetwork):
        engine.connect()
    return captured


def test_connect_args_reach_driver_without_network(factory):
    options = {"connect_timeout": 3, "prepare_threshold": None}
    engine = sync_engine(factory("postgresql://user:password@localhost/db", connect_args=options))
    captured = driver_params(engine)
    assert captured["connect_timeout"] == 3
    assert captured["prepare_threshold"] is None
    assert options == {"connect_timeout": 3, "prepare_threshold": None}
    engine.dispose()


@pytest.mark.parametrize(
    "factory_name,sqlalchemy_name,driver",
    [
        ("create_postgres_engine", "create_engine", "postgresql+psycopg2"),
        ("create_async_postgres_engine", "create_async_engine", "postgresql+asyncpg"),
    ],
)
def test_explicit_driver_preserved(factory_name, sqlalchemy_name, driver, monkeypatch):
    monkeypatch.delenv("PGCONNECT_TIMEOUT", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    from agno.db.postgres import engine as module

    url = f"{driver}://user:p%40ss@localhost/db?sslrootcert=system"
    with patch.object(module, sqlalchemy_name) as create:
        getattr(module, factory_name)(url)
    assert create.call_args.args[0] == make_url(url)
    key = "timeout" if driver.endswith("+asyncpg") else "connect_timeout"
    assert create.call_args.kwargs["connect_args"] == {key: 3}


def test_other_database_rejected_without_echoing_credentials(factory):
    with pytest.raises(ValueError, match="^Expected a PostgreSQL URL$"):
        factory("mysql://user:secret@localhost/db")


def test_factories_create_independent_pools(factory):
    first = sync_engine(factory("postgresql://user:password@localhost/db"))
    second = sync_engine(factory("postgresql://user:password@localhost/db"))
    assert first.pool is not second.pool
    first.dispose()
    second.dispose()


@pytest.mark.parametrize("db_class", [PostgresDb, AsyncPostgresDb])
def test_database_url_path_uses_same_defaults(db_class):
    db = db_class(db_url="postgresql+psycopg://user:password@localhost/db")
    engine = sync_engine(db.db_engine)
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.pool._pre_ping is True
    assert engine.pool._recycle == 3600
    engine.dispose()


def test_shared_engine_does_not_serialize_credentials():
    engine = create_postgres_engine("postgresql://user:secret@localhost/db")
    db = PostgresDb(id="shared-db", db_engine=engine)
    assert db.db_engine is engine
    assert db.to_dict()["db_url"] is None
    engine.dispose()


@pytest.mark.parametrize(
    "query,overrides,expected",
    [
        ("sslrootcert=system", {}, {"sslrootcert": "system"}),
        ("sslrootcert=system&sslmode=require", {}, {"sslrootcert": "system", "sslmode": "require"}),
        (
            "sslrootcert=system",
            {"sslrootcert": "/private/organization.pem", "sslmode": "verify-full"},
            {"sslrootcert": "/private/organization.pem", "sslmode": "verify-full"},
        ),
        (
            "sslrootcert=%2Fcustom%20roots%2Fca.pem&sslmode=verify-full",
            {},
            {"sslrootcert": "/custom roots/ca.pem", "sslmode": "verify-full"},
        ),
    ],
)
def test_native_tls_and_connect_args_precedence(factory, query, overrides, expected, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "/deployment/ca.pem")
    url = "postgres://user%40name:p%40ss%3A%2F%23%25@localhost:6432/db?application_name=test&" + query
    options = {"prepare_threshold": None, **overrides}
    execution = {"logging_token": "test"}
    engine = sync_engine(factory(url, connect_args=options, execution_options=execution, pooler_mode="session"))
    captured = driver_params(engine)
    assert captured["user"] == "user@name" and captured["password"] == "p@ss:/#%"
    assert captured["application_name"] == "test" and captured["prepare_threshold"] is None
    assert {k: v for k, v in captured.items() if k.startswith("ssl")} == expected
    assert "pooler_mode" not in captured and "agno_pooler_mode" not in captured
    assert options == {"prepare_threshold": None, **overrides}
    assert engine.get_execution_options() == {"logging_token": "test", "agno_pooler_mode": "session"}
    assert execution == {"logging_token": "test"}
    engine.dispose()


@pytest.mark.parametrize(
    "mode,options,expected",
    [
        (None, {}, {}),
        ("direct", {}, {}),
        ("session", {}, {}),
        ("transaction", {}, {"prepare_threshold": None}),
        ("statement", {}, {"prepare_threshold": None}),
        ("transaction", {"prepare_threshold": 5}, {"prepare_threshold": 5}),
    ],
)
def test_transaction_pooling_disables_prepared_statements(factory, mode, options, expected):
    original = dict(options)
    engine = sync_engine(factory("postgresql://localhost/db", pooler_mode=mode, connect_args=options))
    captured = driver_params(engine)
    assert {k: v for k, v in captured.items() if k == "prepare_threshold"} == expected
    assert options == original
    engine.dispose()


@pytest.mark.parametrize("mode", [None, "transaction"])
@pytest.mark.parametrize("options,expected", [(None, 0), ({"prepare_threshold": 7}, 7)])
def test_url_prepare_threshold_reaches_driver_as_integer(factory, mode, options, expected):
    url = "postgresql://localhost/db?prepare_threshold=0"
    engine = sync_engine(factory(url, pooler_mode=mode, connect_args=options or {}))
    assert driver_params(engine)["prepare_threshold"] == expected
    engine.dispose()


def test_invalid_url_prepare_threshold_is_rejected_without_credentials(factory):
    with pytest.raises(ValueError, match="^prepare_threshold in the database URL must be an integer$"):
        factory("postgresql://user:secret@localhost/db?prepare_threshold=none")


def test_pooler_mode_accepts_empty_execution_options(factory):
    engine = sync_engine(factory("postgresql://localhost/db", pooler_mode="session", execution_options=None))
    assert engine.get_execution_options() == {"agno_pooler_mode": "session"}
    engine.dispose()


def test_transaction_pooling_preserves_psycopg2_timeout_without_prepare_threshold(monkeypatch):
    monkeypatch.delenv("PGCONNECT_TIMEOUT", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    from agno.db.postgres import engine as module

    with patch.object(module, "create_engine") as create:
        module.create_postgres_engine("postgresql+psycopg2://localhost/db", pooler_mode="transaction")
    assert create.call_args.kwargs["connect_args"] == {"connect_timeout": 3}


def test_invalid_pooler_mode_is_rejected_without_credentials(factory):
    with pytest.raises(ValueError, match="^pooler_mode must be direct, session, transaction or statement$"):
        factory("postgresql://user:secret@localhost/db", pooler_mode="transacton")


@pytest.mark.parametrize("db_class", [PostgresDb, AsyncPostgresDb])
@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_database_uses_factory_without_changing_identity(db_class, scheme, monkeypatch):
    from agno.utils.string import generate_id

    monkeypatch.delenv("PGCONNECT_TIMEOUT", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    url = f"{scheme}://user%40name:p%40ss%3A%2F%23%25@localhost/db?sslrootcert=system"
    db = db_class(db_url=url, db_schema="manuals")
    assert db.id == generate_id(f"{url}#manuals")
    engine = sync_engine(db.db_engine)
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.pool.checkedout() == 0
    params = driver_params(engine)
    assert params["password"] == "p@ss:/#%" and params["user"] == "user@name"
    assert params["connect_timeout"] == 3 and params["sslrootcert"] == "system"
    assert not any(key.startswith("keepalives") for key in params)
    engine.dispose()


@pytest.mark.parametrize(
    "query,override,expected",
    [
        ("", {}, 3),
        ("?connect_timeout=7", {}, "7"),
        ("?connect_timeout=7", {"connect_timeout": 11}, 11),
        ("", {"connect_timeout": 0}, 0),
    ],
)
def test_driver_timeout_is_independent_of_checkout(factory, monkeypatch, query, override, expected):
    monkeypatch.delenv("PGCONNECT_TIMEOUT", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    url = make_url("postgresql://localhost/db" + query)
    args = {"keepalives_idle": 45, **override}
    engine = sync_engine(factory(url, connect_args=args, pool_timeout=23))
    params = driver_params(engine)
    assert params["connect_timeout"] == expected and params["keepalives_idle"] == 45
    assert args == {"keepalives_idle": 45, **override}
    assert engine.pool.timeout() == 23
    assert url.drivername == "postgresql"
    assert "options" not in params
    engine.dispose()


@pytest.mark.parametrize(
    "env,query", [({"PGCONNECT_TIMEOUT": "17"}, ""), ({"PGSERVICE": "tenant"}, ""), ({}, "?service=tenant")]
)
def test_leave_libpq_configuration_alone(factory, monkeypatch, env, query):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    engine = sync_engine(factory("postgresql://localhost/db" + query))
    assert "connect_timeout" not in driver_params(engine)
    engine.dispose()


def test_preserve_driver_specific_timeouts():
    from agno.db.postgres import engine as module

    with patch.object(module, "create_async_engine") as create:
        url = "postgresql+asyncpg://localhost/db?timeout=8.5"
        create_async_postgres_engine(url)
        assert create.call_args.kwargs["connect_args"] == {"timeout": 8.5}
        create_async_postgres_engine(url, connect_args={"timeout": 9})
        assert create.call_args.kwargs["connect_args"] == {"timeout": 9}
    with patch.object(module, "create_engine") as create:
        create_postgres_engine("postgresql+pg8000://localhost/db")
        assert "connect_args" not in create.call_args.kwargs
        with patch.object(module, "find_spec", side_effect=lambda name: object() if name == "psycopg2" else None):
            create_postgres_engine("postgresql://localhost/db")
            assert create.call_args.args[0].drivername == "postgresql+psycopg2"


@pytest.mark.parametrize("db_class", [PostgresDb, AsyncPostgresDb])
def test_url_object_and_injected_pool(db_class):
    url = URL.create("postgres", username="u", password="a:b?c@", host="localhost", database="db")
    db = db_class(db_url=url)
    assert db.db_engine.url.password == url.password
    assert db.db_url is url
    factory = create_postgres_engine if db_class is PostgresDb else create_async_postgres_engine
    engine = factory(url, pool_pre_ping=False, pool_size=2, max_overflow=1)
    assert db_class(db_engine=engine, db_url="ignored").db_engine is engine
    assert engine.pool.size() == 2 and engine.pool._pre_ping is False
    sync_engine(engine).dispose()
    sync_engine(db.db_engine).dispose()


def test_malformed_url_does_not_echo_credentials(factory):
    with pytest.raises(ValueError, match="^Invalid PostgreSQL URL$"):
        factory("postgresql://user:secret@localhost:invalid/db?password=secret")


def test_invalid_query_argument_does_not_echo_credentials(factory):
    from sqlalchemy.exc import ArgumentError

    with pytest.raises((ArgumentError, ValueError), match="^Invalid PostgreSQL engine or URL options$"):
        factory("postgresql://localhost/db?port=secret")


@pytest.mark.parametrize("mode", ["direct", "session", "transaction"])
@pytest.mark.parametrize(
    "timeout,expected",
    [(None, 3), ("0", 3), ("-1", 3), ("60", 3), ("2", 2), ("2.0", 2), (1, 1), (60, 3), (0.5, 1), ("0.5", 1)],
)
def test_bounded_connect_parameters_leave_application_engine_unchanged(mode, timeout, expected, monkeypatch):
    from agno.db.postgres._bounded import bounded_engine

    monkeypatch.delenv("PGCONNECT_TIMEOUT", raising=False)
    monkeypatch.delenv("PGSERVICE", raising=False)
    url = "postgresql://localhost/db?sslrootcert=system"
    args = {"options": "-c search_path=app"}
    if isinstance(timeout, str):
        url += "&connect_timeout=" + timeout
    elif timeout is not None:
        args["connect_timeout"] = timeout
    source = create_postgres_engine(url, pooler_mode=mode, connect_args=args)
    bounded = bounded_engine(source, capacity=1)
    try:
        with patch.object(source.dialect, "connect", side_effect=RuntimeError("stop before network")) as connect:
            with pytest.raises(RuntimeError, match="stop before network"):
                bounded.connect()
            params = connect.call_args.kwargs
            assert params["connect_timeout"] == expected
            assert params["sslrootcert"] == "system"
            assert params["options"].startswith("-c search_path=app")
            if mode != "direct":
                assert params["options"] == "-c search_path=app"
            with pytest.raises(RuntimeError, match="stop before network"):
                source.connect()
            assert connect.call_args.kwargs["connect_timeout"] == (3 if timeout is None else timeout)
            assert connect.call_args.kwargs["options"] == "-c search_path=app"
    finally:
        bounded.dispose()
        source.dispose()


def test_local_postgres_url(monkeypatch, capsys):
    from agno.db.postgres import is_local_postgres_url

    for name in ("PGHOSTADDR", "PGSERVICE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PGHOST", "elsewhere")
    for host in ("localhost", "127.0.0.1", "127.0.1.2", "[::1]"):
        assert is_local_postgres_url(f"postgresql://{host}/db")
    assert is_local_postgres_url(URL.create("postgresql+asyncpg", host="::1", password="private"))
    assert is_local_postgres_url("postgres://worker/db", allowed_hosts=["worker"])
    for url in (
        "postgres://worker/db",
        "postgresql:///db",
        "postgresql://localhost:bad/db",
        "sqlite://localhost/db",
        "invalid private",
        "postgresql://127.0.0.1,remote/db",
    ):
        assert not is_local_postgres_url(url)
    url = "postgresql://name:private@localhost/db"
    for key in ("host", "hostaddr", "service", "conninfo", "dsn"):
        assert not is_local_postgres_url(f"{url}?{key}=remote")
    for name in ("PGHOSTADDR", "PGSERVICE"):
        monkeypatch.setenv(name, "other")
        assert not is_local_postgres_url(url)
        monkeypatch.delenv(name)
    assert "private" not in str(capsys.readouterr())
