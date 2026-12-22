import pytest
from sqlalchemy import create_engine

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from agno.os.public import PublicSurface, RateLimit


def test_object_selection_identity_and_stable_namespace():
    db = PostgresDb(db_engine=create_engine("postgresql+psycopg://unused:unused@127.0.0.1:1/unused"))
    visible = Agent(id="visible")
    surface = PublicSurface(agents=[visible, visible])
    os = AgentOS(id="stable", db=db, agents=[visible], public=surface, auto_provision_dbs=False, telemetry=False)
    os.get_app()
    assert surface.agents == [visible] and surface.namespace == "stable"
    with pytest.raises(ValueError, match="not prepared"):
        surface.limiter
    for invalid in (
        PublicSurface(agents=[Agent(id="visible")]),
        PublicSurface(agents=[object()]),
        PublicSurface(namespace=""),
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
