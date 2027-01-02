from dataclasses import replace

import pytest
from sqlalchemy import create_engine

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from agno.os.public import PublicSurface, RateLimit


@pytest.fixture
def db():
    return PostgresDb(db_engine=create_engine("postgresql+psycopg://unused:unused@127.0.0.1:1/unused"))


@pytest.mark.parametrize(
    "os_id, namespace, expected",
    [
        (None, None, "default"),
        ("stable", None, "stable"),
        ("stable", "custom", "custom"),
        ("My OS", "custom", "custom"),
        (None, "custom", "custom"),
    ],
)
def test_public_rate_limit_namespace(db, os_id, namespace, expected):
    surface = PublicSurface(namespace=namespace)
    agent_os = AgentOS(id=os_id, db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    agent_os.get_app()
    assert surface.namespace == namespace
    assert surface._limiter.namespace == expected


@pytest.mark.parametrize("namespace", ["", " ", "bad/name", "-leading", "a" * 65, 0])
def test_invalid_public_rate_limit_namespace(db, namespace):
    surface = PublicSurface(namespace=namespace)
    agent_os = AgentOS(id="stable", db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    with pytest.raises(ValueError, match=r"PublicSurface\.namespace"):
        agent_os.get_app()


@pytest.mark.parametrize("os_id", ["", "My OS", "bad/id"])
def test_invalid_id_used_as_namespace_identifies_the_setting(db, os_id):
    agent_os = AgentOS(id=os_id, db=db, public=PublicSurface(), auto_provision_dbs=False, telemetry=False)
    with pytest.raises(ValueError, match=r"AgentOS\.id"):
        agent_os.get_app()


@pytest.mark.parametrize("namespace", [None, "default", "shared"])
def test_reused_surface_resolves_namespace_per_app(db, namespace):
    surface = PublicSurface(namespace=namespace)
    first = AgentOS(db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    second = AgentOS(id="second", db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    first.get_app()
    first_limiter = first.public._limiter
    second.get_app()
    first.get_app()

    assert first.public._limiter is first_limiter
    assert first_limiter.namespace == (namespace or "default")
    assert second.public._limiter is not first_limiter
    assert second.public._limiter.namespace == (namespace or "second")


def test_explicit_namespace_matching_previous_id_wins_on_reuse(db):
    surface = PublicSurface()
    first = AgentOS(id="support", db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    first.get_app()

    surface.namespace = "support"
    second = AgentOS(id="support-mcp", db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    second.get_app()
    assert second.public._limiter.namespace == "support"


def test_copying_a_surface_does_not_copy_an_inferred_namespace(db):
    surface = PublicSurface()
    first = AgentOS(db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    first.get_app()

    second = AgentOS(id="second", db=db, public=replace(surface), auto_provision_dbs=False, telemetry=False)
    second.get_app()
    assert second.public._limiter.namespace == "second"


def test_reused_surface_validates_a_new_override(db):
    surface = PublicSurface()
    first = AgentOS(db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    first.get_app()
    surface.namespace = ""
    second = AgentOS(id="second", db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    with pytest.raises(ValueError, match="namespace"):
        second.get_app()


def test_failed_bind_does_not_set_a_namespace(db):
    surface = PublicSurface(mcp=True)
    agent_os = AgentOS(db=db, public=surface, auto_provision_dbs=False, telemetry=False)
    with pytest.raises(ValueError, match="Public MCP"):
        agent_os.get_app()
    assert surface.namespace is None


def test_object_selection_identity(db):
    visible = Agent(id="visible")
    surface = PublicSurface(agents=[visible, visible])
    os = AgentOS(db=db, agents=[visible], public=surface, auto_provision_dbs=False, telemetry=False)
    os.get_app()
    assert surface.agents == [visible]
    with pytest.raises(ValueError, match="not prepared"):
        surface.limiter
    for invalid in (
        PublicSurface(agents=[Agent(id="visible")]),
        PublicSurface(agents=[object()]),
    ):
        instance = AgentOS(db=db, agents=[visible], public=invalid, telemetry=False, auto_provision_dbs=False)
        with pytest.raises(ValueError):
            instance.get_app()


def test_rate_limits_reject_invalid_values():
    with pytest.raises(ValueError):
        RateLimit(0, 1)


@pytest.mark.asyncio
async def test_private_run_requires_service_verification_for_this_app():
    from starlette.requests import Request

    from agno.os.auth import _verify_public_run_token

    app = object()
    request = Request({"type": "http", "headers": [], "app": app})
    request.state.authenticated = True
    request.state.user_id = "sa:hook"
    request.state.service_account_name = "hook"
    request.state._agno_verified_pat_app = object()
    assert not await _verify_public_run_token(request)


def test_public_limiter_rejects_statement_pooling():
    from agno.db.postgres import create_postgres_engine
    from agno.os.public._limits import PublicLimiter

    engine = create_postgres_engine("postgresql://user:secret@localhost/db", pooler_mode="statement")
    with pytest.raises(ValueError, match="statement pooling") as error:
        PublicLimiter(engine, "docs")
    assert "secret" not in str(error.value)
    engine.dispose()
