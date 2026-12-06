"""Offline storage algebra tests; these do not establish PostgreSQL concurrency."""

from unittest.mock import Mock

import pytest
from sqlalchemy import JSON, Column, ForeignKeyConstraint, Integer, MetaData, String, Table, create_engine, select, text
from sqlalchemy.exc import DBAPIError, OperationalError, SQLAlchemyError

from agno.db.postgres import AsyncPostgresDb, PostgresDb
from agno.db.postgres.schemas import get_table_schema_definition
from agno.sandbox.base import SandboxError
from agno.sandbox.postgres import SandboxCreateBusy, SandboxLease, _SandboxStore


def attempt(**changes):
    return {
        "agent_id": "agent",
        "generation": 42,
        "epoch": 1,
        "token": "attempt-token",
        "scope": {"namespace": "test", "endpoint": "digest", "organization": "org", "target": "us"},
        "found": None,
        **changes,
    }


@pytest.fixture
def storage():
    db = PostgresDb(db_url="postgresql+psycopg://test:test@localhost:1/test")
    store = _SandboxStore(db, track_unconfirmed_create=True)
    metadata = MetaData()
    store.creates = Table(
        "creates",
        metadata,
        Column("namespace", String, primary_key=True),
        Column("session_id", String, primary_key=True),
        Column("agent_id", String, nullable=False),
        Column("generation", Integer, nullable=False),
        Column("epoch", Integer, nullable=False),
        Column("token", String, nullable=False),
        Column("scope", JSON, nullable=False),
        Column("found", String, nullable=True),
    )
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    lease = SandboxLease("agent", "session", "user", "run", 1, "owner")
    yield store, engine, lease
    engine.dispose()
    db.db_engine.dispose()


def test_tracking_schema_outlives_sessions_and_blocks_cross_agent_recreation():
    schema = get_table_schema_definition("sandbox_creates")
    assert {name for name, field in schema.items() if field.get("primary_key")} == {"namespace", "session_id"}
    assert not any("foreign_key" in field for field in schema.values())
    assert schema["found"]["nullable"] is True
    assert schema["token"]["nullable"] is False
    assert schema["generation"]["type"]().precision >= 39


@pytest.mark.parametrize("adapter", [PostgresDb, AsyncPostgresDb])
def test_adapter_resolves_tracking_table_without_creating_unrelated_tables(adapter):
    db = adapter(db_url="postgresql+psycopg://test:test@localhost:1/test", sandbox_table="bindings")
    assert db.sandbox_create_table_name != db.sandbox_table_name
    assert len(db.sandbox_create_table_name.encode()) <= 63


def test_untracked_store_keeps_unsupported_connection_behavior():
    db = PostgresDb(db_url="sqlite://")
    _SandboxStore(db)
    with pytest.raises(SandboxError, match="PostgreSQL"):
        _SandboxStore(db, track_unconfirmed_create=True)


def test_guard_rejects_autocommit_before_executing_sql():
    connection = Mock()
    connection.dialect.driver = "psycopg"
    connection.dialect.detect_autocommit_setting.return_value = True
    with pytest.raises(SandboxError, match="autocommit"):
        _SandboxStore._check_tracking_connection(connection)
    connection.execute.assert_not_called()


@pytest.mark.parametrize("isolation", ["serializable", "repeatable read", "read uncommitted"])
def test_guard_rejects_wrong_actual_transaction_isolation(isolation):
    connection = Mock()
    connection.dialect.driver = "psycopg"
    connection.dialect.detect_autocommit_setting.return_value = False
    connection.execute.return_value.scalar_one.return_value = isolation
    with pytest.raises(SandboxError, match="READ COMMITTED"):
        _SandboxStore._check_tracking_connection(connection)
    connection.execution_options.assert_not_called()


def test_intent_survives_new_store_and_cannot_be_replaced(storage):
    store, engine, lease = storage
    record = {"generation": 42, "create_attempt": attempt()}
    with engine.begin() as connection:
        store._write_create_attempt(connection, lease, record)
    assert "create_attempt" not in record
    restarted = _SandboxStore(store.db, track_unconfirmed_create=True)
    restarted.creates = store.creates
    with engine.begin() as connection:
        assert restarted._load_create_attempt(connection, lease.session_id) == attempt()
        with pytest.raises(SandboxError, match="identity"):
            restarted._write_create_attempt(
                connection, lease, {"generation": 42, "create_attempt": attempt(token="new")}
            )
        assert connection.execute(select(store.creates.c.token)).scalar_one() == "attempt-token"


def test_untagged_removal_is_refused(storage):
    store, engine, lease = storage
    with engine.begin() as connection:
        store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt()})
        with pytest.raises(SandboxError, match="resolution"):
            store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": None})


def test_early_id_is_saved_and_virtual_state_does_not_enter_binding(storage):
    store, engine, lease = storage
    computer = {"provider_ref": "sandbox", "agent_id": "agent", "session_id": "session", "generation": 42}
    with engine.begin() as connection:
        store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt()})
        record = {"generation": 42, "computer": computer}
        store._write_create_attempt(connection, lease, record)
        assert connection.execute(select(store.creates.c.found)).scalar_one() == "sandbox"
        assert record == {"generation": 42, "computer": computer}


@pytest.mark.parametrize(
    "resolution",
    [
        {"kind": "bound", "token": "wrong"},
        {"kind": "bound", "token": "attempt-token"},
        {"kind": "tied_removal", "token": "attempt-token", "found": "wrong"},
        {"kind": "ttl", "token": "attempt-token"},
    ],
)
def test_invalid_resolution_preserves_the_row(storage, resolution):
    store, engine, lease = storage
    with engine.begin() as connection:
        store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt()})
        with pytest.raises(SandboxError):
            store._write_create_attempt(
                connection, lease, {"generation": 42, "create_attempt": None, "create_resolution": resolution}
            )
        assert connection.execute(select(store.creates.c.token)).scalar_one() == "attempt-token"


def test_bound_resolution_requires_matching_computer(storage):
    store, engine, lease = storage
    with engine.begin() as connection:
        store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt()})
        record = {
            "generation": 42,
            "computer": {"provider_ref": "sandbox", "agent_id": "agent", "session_id": "session", "generation": 42},
            "create_attempt": None,
            "create_resolution": {"kind": "bound", "token": "attempt-token", "found": "sandbox"},
        }
        store._write_create_attempt(connection, lease, record)
        assert connection.execute(select(store.creates)).first() is None
        assert "create_attempt" not in record and "create_resolution" not in record


@pytest.mark.parametrize(
    "changes", [{"found": ""}, {"found": 3}, {"epoch": True}, {"generation": 0}, {"token": ""}, {"scope": {}}]
)
def test_malformed_intent_is_refused_before_insert(storage, changes):
    store, engine, lease = storage
    with engine.begin() as connection:
        with pytest.raises(SandboxError, match="malformed"):
            store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt(**changes)})
        assert connection.execute(select(store.creates)).first() is None


def test_tracking_schema_validation_accepts_expected_shape(storage):
    store, _, _ = storage
    schema = get_table_schema_definition("sandbox_creates")
    store.creates = Table(
        "expected",
        MetaData(),
        *[
            Column(name, config["type"](), nullable=config["nullable"], primary_key=config.get("primary_key", False))
            for name, config in schema.items()
        ],
    )
    store._validate_create_table()


@pytest.mark.parametrize("ondelete", [None, "RESTRICT", "CASCADE", "SET NULL"])
def test_tracking_rejects_all_foreign_keys(storage, ondelete):
    store, _, _ = storage
    store.creates.append_constraint(ForeignKeyConstraint(["session_id"], ["sessions.session_id"], ondelete=ondelete))
    with pytest.raises(SandboxError, match="no foreign keys"):
        store._validate_create_table()


def test_intent_write_rollback_leaves_no_record(storage):
    store, engine, lease = storage
    with pytest.raises(RuntimeError):
        with engine.begin() as connection:
            store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt()})
            raise RuntimeError("simulate binding write failure")
    with engine.begin() as connection:
        assert store._load_create_attempt(connection, "session") is None


def test_other_agent_and_generation_cannot_replace_or_discharge_record(storage):
    store, engine, lease = storage
    with engine.begin() as connection:
        store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt()})
    replacement = SandboxLease("other-agent", "session", "user", "new-run", 1, "new-owner")
    with engine.begin() as connection:
        assert store._load_create_attempt(connection, replacement.session_id) == attempt()
        with pytest.raises(SandboxError):
            store._write_create_attempt(
                connection,
                replacement,
                {
                    "generation": 99,
                    "create_attempt": None,
                    "create_resolution": {"kind": "unsent", "token": "attempt-token"},
                },
            )
        assert store._load_create_attempt(connection, replacement.session_id) == attempt()


def test_unsent_resolution_is_fenced_by_epoch(storage):
    store, engine, lease = storage
    with engine.begin() as connection:
        store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt()})
        replacement = SandboxLease("agent", "session", "user", "run", 2, "new-owner")
        with pytest.raises(SandboxError):
            store._write_create_attempt(
                connection,
                replacement,
                {
                    "generation": 42,
                    "create_attempt": None,
                    "create_resolution": {"kind": "unsent", "token": "attempt-token"},
                },
            )
        store._write_create_attempt(
            connection,
            lease,
            {
                "generation": 42,
                "create_attempt": None,
                "create_resolution": {"kind": "unsent", "token": "attempt-token"},
            },
        )
        assert store._load_create_attempt(connection, "session") is None


def test_new_intent_cannot_skip_durable_pending_state(storage):
    store, engine, lease = storage
    with engine.begin() as connection:
        with pytest.raises(SandboxError):
            store._write_create_attempt(
                connection, lease, {"generation": 42, "create_attempt": attempt(found="sandbox")}
            )
        assert store._load_create_attempt(connection, "session") is None


def test_new_intent_cannot_be_resolved_in_the_inserting_operation(storage):
    store, engine, lease = storage
    with engine.begin() as connection:
        with pytest.raises(SandboxError):
            store._write_create_attempt(
                connection,
                lease,
                {
                    "generation": 42,
                    "create_attempt": attempt(),
                    "create_resolution": {"kind": "unsent", "token": "attempt-token"},
                },
            )
        assert store._load_create_attempt(connection, "session") is None


def test_early_reference_failure_rolls_back_savepoint_and_keeps_outer_transaction(storage):
    store, engine, lease = storage
    with engine.begin() as connection:
        store._write_create_attempt(connection, lease, {"generation": 42, "create_attempt": attempt()})
        connection.execute(
            text("CREATE TRIGGER reject_reference BEFORE UPDATE ON creates BEGIN SELECT RAISE(FAIL, 'failed'); END")
        )
        store._write_create_attempt(
            connection,
            lease,
            {
                "generation": 42,
                "computer": {"agent_id": "agent", "session_id": "session", "generation": 42, "provider_ref": "sandbox"},
            },
        )
        assert connection.in_transaction()
        assert store._load_create_attempt(connection, "session")["found"] is None
    with engine.begin() as connection:
        assert store._load_create_attempt(connection, "session")["found"] is None


def test_early_reference_failure_does_not_hide_broken_outer_transaction(storage, monkeypatch):
    store, _, lease = storage
    monkeypatch.setattr(store, "_load_create_attempt", lambda connection, session_id: attempt())
    connection = Mock()
    connection.begin_nested.side_effect = SQLAlchemyError("connection lost")
    connection.in_transaction.return_value = False
    with pytest.raises(SQLAlchemyError, match="connection lost"):
        store._write_create_attempt(
            connection,
            lease,
            {
                "generation": 42,
                "computer": {"agent_id": "agent", "session_id": "session", "generation": 42, "provider_ref": "sandbox"},
            },
        )


class _LockNotAvailable(Exception):
    sqlstate = pgcode = "55P03"


@pytest.mark.parametrize("error_type", [OperationalError, DBAPIError])
def test_a_busy_attempt_row_is_reported_whichever_error_class_the_driver_uses(storage, error_type):
    # asyncpg surfaces a NOWAIT lock failure as the DBAPI base error, psycopg as OperationalError.
    store, _, _ = storage
    connection = Mock()
    connection.execute.side_effect = error_type("select", {}, _LockNotAvailable())
    with pytest.raises(SandboxCreateBusy):
        store._lock_create_nowait(connection, "session", "attempt-token")


def test_another_database_error_while_locking_the_attempt_row_is_not_reported_as_busy(storage):
    store, _, _ = storage
    connection = Mock()
    connection.execute.side_effect = DBAPIError("select", {}, Exception("connection reset"))
    with pytest.raises(DBAPIError):
        store._lock_create_nowait(connection, "session", "attempt-token")
