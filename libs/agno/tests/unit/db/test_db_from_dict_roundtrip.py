from unittest.mock import Mock, patch

import pytest
from sqlalchemy.engine import Engine

from agno.db.sqlite.sqlite import SqliteDb


@pytest.fixture
def mock_pg_engine():
    engine = Mock(spec=Engine)
    engine.url = "postgresql://localhost/test"
    return engine


class TestSqliteDbFromDictRoundTrip:
    def test_v25_fields_survive_roundtrip(self):
        original = SqliteDb(
            db_file="/tmp/test.db",
            session_table="s",
            learnings_table="custom_learnings",
            approvals_table="custom_approvals",
            schedules_table="custom_schedules",
            schedule_runs_table="custom_schedule_runs",
        )

        restored = SqliteDb.from_dict(original.to_dict())

        assert restored.learnings_table_name == "custom_learnings"
        assert restored.approvals_table_name == "custom_approvals"
        assert restored.schedules_table_name == "custom_schedules"
        assert restored.schedule_runs_table_name == "custom_schedule_runs"

    def test_all_fields_survive_roundtrip(self):
        original = SqliteDb(
            db_file="/tmp/test.db",
            session_table="s",
            memory_table="m",
            metrics_table="met",
            eval_table="e",
            knowledge_table="k",
            traces_table="t",
            spans_table="sp",
            versions_table="v",
            components_table="comp",
            component_configs_table="cc",
            component_links_table="cl",
            learnings_table="l",
            schedules_table="sch",
            schedule_runs_table="sr",
            approvals_table="a",
        )

        serialized = original.to_dict()
        restored = SqliteDb.from_dict(serialized)

        assert restored.session_table_name == "s"
        assert restored.memory_table_name == "m"
        assert restored.metrics_table_name == "met"
        assert restored.eval_table_name == "e"
        assert restored.knowledge_table_name == "k"
        assert restored.trace_table_name == "t"
        assert restored.span_table_name == "sp"
        assert restored.versions_table_name == "v"
        assert restored.components_table_name == "comp"
        assert restored.component_configs_table_name == "cc"
        assert restored.component_links_table_name == "cl"
        assert restored.learnings_table_name == "l"
        assert restored.schedules_table_name == "sch"
        assert restored.schedule_runs_table_name == "sr"
        assert restored.approvals_table_name == "a"

    def test_defaults_used_when_fields_absent(self):
        restored = SqliteDb.from_dict({"db_file": "/tmp/test.db"})

        assert restored.learnings_table_name == "agno_learnings"
        assert restored.approvals_table_name == "agno_approvals"
        assert restored.schedules_table_name == "agno_schedules"
        assert restored.schedule_runs_table_name == "agno_schedule_runs"


class TestPostgresDbFromDictRoundTrip:
    @patch("agno.db.postgres.postgres.create_postgres_engine")
    def test_v25_fields_survive_roundtrip(self, mock_create_engine, mock_pg_engine):
        mock_create_engine.return_value = mock_pg_engine

        from agno.db.postgres.postgres import PostgresDb

        original = PostgresDb(
            db_url="postgresql://localhost/test",
            learnings_table="custom_learnings",
            approvals_table="custom_approvals",
            schedules_table="custom_schedules",
            schedule_runs_table="custom_schedule_runs",
        )

        serialized = original.to_dict()
        restored = PostgresDb.from_dict(serialized)

        assert restored.learnings_table_name == "custom_learnings"
        assert restored.approvals_table_name == "custom_approvals"
        assert restored.schedules_table_name == "custom_schedules"
        assert restored.schedule_runs_table_name == "custom_schedule_runs"


@pytest.mark.parametrize("asynchronous", [False, True])
def test_postgres_trusted_roundtrip_and_registry_restart(asynchronous):
    import json

    from agno.agent import Agent
    from agno.db.postgres import AsyncPostgresDb, PostgresDb
    from agno.exceptions import ComponentRehydrationError
    from agno.registry import Registry
    from agno.team import Team
    from agno.workflow import Workflow

    cls = AsyncPostgresDb if asynchronous else PostgresDb
    url = "postgresql://user:original@localhost/db?sslpassword=query-secret"
    old = cls(
        id="runtime",
        db_schema="custom",
        db_url=url,
        session_table="custom_sessions",
        job_table="custom_jobs",
        auth_tokens_table="custom_tokens",
        create_schema=False,
    )
    trusted = old.to_dict()
    assert trusted["db_url"] == url
    assert cls.from_dict(trusted).to_dict() == trusted
    assert Agent.from_dict({"db": trusted}).db.db_engine.url.password == "original"
    replacement = cls(
        id="runtime", db_schema="custom", db_url="postgres://user:rotated@localhost/db", create_schema=False
    )
    registry = Registry()
    registry.add_db(replacement)
    for component in (Agent(db=old), Team(members=[], db=old), Workflow(name="test", steps=[], db=old)):
        serialized = json.dumps(component.to_dict())
        assert all(secret not in serialized for secret in ("db_url", "original", "query-secret", "localhost"))
        config = json.loads(serialized)
        assert config["db"]["db_schema"] == "custom"
        rebuilt = type(component).from_dict(config, registry=registry, strict=True)
        assert rebuilt.db.db_engine is replacement.db_engine
        assert rebuilt.db.create_schema is False
        assert rebuilt.db.session_table_name == "custom_sessions"
        assert rebuilt.db.job_table_name == "custom_jobs"
        assert rebuilt.db.auth_tokens_table_name == "custom_tokens"
        with pytest.raises(ComponentRehydrationError):
            type(component).from_dict(config, registry=Registry(), strict=True)
    with pytest.raises(ValueError, match="masked"):
        cls.from_dict({"db_url": "postgresql://user:***@localhost/db"})
    with pytest.raises(ComponentRehydrationError, match="schema"):
        Agent.from_dict({"db": {**trusted, "db_schema": "other"}}, registry=registry)


def test_bad_legacy_url_is_not_logged(caplog):
    from agno.db.utils import db_from_dict

    data = {"type": "postgres", "db_url": "postgresql://user:secret@localhost:secret/db?password=secret"}
    assert db_from_dict(data) is None
    assert "secret" not in caplog.text


def test_application_data_named_db_is_kept():
    from agno.agent import Agent
    from agno.db.utils import component_config_without_credentials

    state = {"db": {"id": "inventory", "count": 3}, "rows": [{"db": {"id": "archive", "count": 1}}]}
    config = Agent(name="a", session_state=state, dependencies=state).to_dict()
    assert config["session_state"] == state
    assert config["dependencies"] == state

    # A connection is still removed there, and an id still marks a database everywhere else.
    connection = {"db": {"id": "main", "db_url": "postgresql://user:secret@host/db"}}
    assert component_config_without_credentials({"session_state": connection}) == {
        "session_state": {"db": {"id": "main"}}
    }
    assert component_config_without_credentials({"metadata": {"db": {"id": "main", "token": "secret"}}}) == {
        "metadata": {"db": {"id": "main"}}
    }
