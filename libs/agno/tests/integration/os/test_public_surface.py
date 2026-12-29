"""Composed public HTTP routes with two apps sharing real PostgreSQL quotas."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from agno.os.public import PublicSurface, RateLimit
from agno.run.workflow import workflow_run_output_event_from_dict
from agno.tools import ToolResult, tool
from agno.workflow import Step, StepInput, StepOutput, Workflow
from agno.workflow.types import StepProgress

pytestmark = pytest.mark.skipif(not os.getenv("AGNO_PAGE_TEST_DB_URL"), reason="requires isolated local PostgreSQL")


@pytest.fixture(scope="module")
def engine():
    url = make_url(os.environ["AGNO_PAGE_TEST_DB_URL"])
    assert url.host in ("localhost", "127.0.0.1", "::1")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    name = "agno_public_" + uuid4().hex[:12]
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    target = create_engine(url.set(database=name), connect_args={"connect_timeout": 3})
    try:
        yield target
    finally:
        target.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


class SyncInput(BaseModel):
    reason: str


def sync_step(step_input: StepInput) -> StepOutput:
    return StepOutput(content={"success": True, "input": str(step_input.input)})


def application(engine, namespace, *, limit=100, executor=sync_step):
    db = PostgresDb(db_engine=engine)
    visible, hidden = Agent(id="docs-agent", name="Docs", instructions="private prompt"), Agent(id="hidden")
    workflow = Workflow(
        id="sync-docs", name="Sync", input_schema=SyncInput, db=db, steps=[Step(name="sync", executor=executor)]
    )
    public = PublicSurface(
        agents=[visible], workflows=[workflow], namespace=namespace, limits={"run": RateLimit(limit, limit)}
    )
    agent_os = AgentOS(
        id="test-public",
        db=db,
        agents=[visible, hidden],
        workflows=[workflow],
        public=public,
        internal_service_token="shared-internal-token",
        telemetry=False,
        auto_provision_dbs=False,
        cors_allowed_origins=["https://docs.example.com"],
    )
    return agent_os.get_app(), public


def test_two_apps_share_atomic_admission_and_reject_overrides(engine):
    namespace = "test-" + uuid4().hex[:8]
    first, p1 = application(engine, namespace, limit=5)
    second, p2 = application(engine, namespace, limit=5)
    with TestClient(first) as a, TestClient(second) as b:
        assert a.get("/agents").json() == [{"id": "docs-agent", "name": "Docs", "description": ""}]
        assert a.get("/agents/hidden").status_code == 404
        invalid = {"Authorization": "Bearer agno_pat_unknown"}
        for path in ("/agents/hidden/runs", "/agents/unknown/runs"):
            assert a.post(path, headers=invalid, data={"message": "hello"}).status_code == 401
        assert a.get("/config").status_code == 404
        assert a.get("/readyz").status_code == 200
        # Malformed admitted requests still consume the shared allowance.
        clients = [a, b]

        def attempt(index):
            return (
                clients[index % 2]
                .post("/agents/docs-agent/runs", data={"message": "hello", "user_id": "spoof"})
                .status_code
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(attempt, range(10)))
        assert statuses.count(400) == 5 and statuses.count(429) == 5
        assert p1.limiter.consume("cancel", client_id="testclient").allowed
        assert p2.limiter.consume("cancel", client_id="testclient").allowed
        response = a.post(
            "/agents/docs-agent/runs", data={"message": "hello"}, headers={"Origin": "https://docs.example.com"}
        )
        assert response.status_code == 429
        assert response.headers["access-control-allow-origin"] == "https://docs.example.com"
        assert int(response.headers["retry-after"]) > 0


def test_workflow_authentication_while_chat_is_anonymous(engine):
    app, _ = application(engine, "test-" + uuid4().hex[:8])
    with TestClient(app) as client:
        payload = {"message": '{"reason":"test"}', "stream": "false"}
        assert client.post("/workflows/sync-docs/runs", data=payload).status_code == 401
        for bearer in ("unknown", "agno_pat_unknown"):
            assert (
                client.post(
                    "/workflows/sync-docs/runs", data=payload, headers={"Authorization": "Bearer " + bearer}
                ).status_code
                == 401
            )
        assert (
            client.post(
                "/workflows/sync-docs/runs",
                data=payload,
                headers=[("Authorization", "Bearer shared-internal-token"), ("Authorization", "Bearer invalid")],
            ).status_code
            == 401
        )
        # Internal execution accepts scheduler fields; arbitrary bearer presence does not.
        response = client.post(
            "/workflows/sync-docs/runs",
            data={**payload, "user_id": "schedule-owner"},
            headers={"Authorization": "Bearer shared-internal-token"},
        )
        assert response.status_code == 200, response.text
        run = response.json()
        status = client.get(
            f"/workflows/sync-docs/runs/{run['run_id']}",
            params={"session_id": run["session_id"]},
            headers={"Authorization": "Bearer shared-internal-token"},
        )
        assert status.status_code == 200, status.text
        assert (
            client.post(
                "/agents/docs-agent/runs",
                data={"message": "hi", "user_id": "spoof"},
                headers={"Authorization": "Bearer unknown"},
            ).status_code
            == 400
        )


async def sync_step_with_progress(step_input: StepInput):
    yield StepProgress(content="Processed 1 of 1 pages", data={"processed": 1, "discovered": 1})
    yield StepOutput(content={"status": "completed", "discovered": 1, "updated": 1})


def test_protected_sync_streams_step_progress_only_to_the_trusted_token(engine):
    app, _ = application(engine, "test-" + uuid4().hex[:8], executor=sync_step_with_progress)
    payload = {"message": '{"reason":"test"}', "stream": "true"}
    with TestClient(app) as client:
        assert client.post("/workflows/sync-docs/runs", data=payload).status_code == 401
        with client.stream(
            "POST",
            "/workflows/sync-docs/runs",
            data=payload,
            headers={"Authorization": "Bearer shared-internal-token"},
        ) as response:
            assert response.status_code == 200, response.read()
            events = [
                workflow_run_output_event_from_dict(json.loads(line[6:]))
                for line in response.iter_lines()
                if line.startswith("data: ")
            ]

    names = [event.event for event in events]
    progress = events[names.index("StepProgress")]
    assert (progress.content, progress.data) == ("Processed 1 of 1 pages", {"processed": 1, "discovered": 1})
    assert names.index("StepProgress") < names.index("WorkflowCompleted")
    assert events[names.index("WorkflowCompleted")].content == {"status": "completed", "discovered": 1, "updated": 1}


@pytest.mark.parametrize("internal", [False, True])
def test_authenticated_workflow_retains_operator_step_diagnostics(engine, internal):
    import time

    from agno.db.schemas.service_accounts import ServiceAccount
    from agno.os.service_accounts import generate_token

    def failed_step(step_input: StepInput) -> StepOutput:
        return StepOutput(content="operator-diagnostic-marker", success=False, error="operator-step-error")

    app, _ = application(engine, "diagnostic-" + uuid4().hex[:8], executor=failed_step)
    with TestClient(app) as client:
        token = "shared-internal-token"
        if not internal:
            token, digest, prefix = generate_token()
            PostgresDb(db_engine=engine).create_service_account(
                ServiceAccount(
                    id=str(uuid4()),
                    name="operator",
                    token_hash=digest,
                    token_prefix=prefix,
                    scopes=["workflows:sync-docs:run"],
                    created_at=int(time.time()),
                ).to_dict()
            )
        response = client.post(
            "/workflows/sync-docs/runs",
            data={"message": '{"reason":"operator check"}', "stream": "false"},
            headers={"Authorization": "Bearer " + token},
        )
        assert response.status_code == 200, response.text
        assert "operator-diagnostic-marker" in response.text and "operator-step-error" in response.text


@pytest.mark.parametrize("selected", [False, True])
def test_scoped_service_credentials_and_native_mcp(engine, selected):
    import time

    from agno.db.schemas.service_accounts import ServiceAccount
    from agno.os import MCPConfig
    from agno.os.public import get_public_client_id
    from agno.os.service_accounts import DEFAULT_SERVICE_ACCOUNT_SCOPES, generate_token

    db = PostgresDb(db_engine=engine)
    workflow = Workflow(
        id="scoped-sync",
        name="Scoped sync",
        input_schema=SyncInput,
        db=db,
        steps=[Step(name="sync", executor=sync_step)],
    )

    def identity_echo() -> str:
        return get_public_client_id()

    public = PublicSurface(
        workflows=[workflow] if selected else [],
        mcp=True,
        namespace="scoped-" + uuid4().hex[:8],
        client_id=lambda request: "resolved-client",
    )
    server = AgentOS(
        id="scoped",
        db=db,
        workflows=[workflow],
        public=public,
        internal_service_token="internal-scoped-test",
        telemetry=False,
        auto_provision_dbs=False,
        mcp=MCPConfig(tools=[identity_echo], default_tools=False, lifecycle_tools=False, stateless=True),
    )
    with TestClient(server.get_app(), base_url="http://localhost") as client:

        def mint(scopes, **kwargs):
            token, digest, prefix = generate_token()
            db.create_service_account(
                ServiceAccount(
                    id=str(uuid4()),
                    name="test-" + uuid4().hex[:8],
                    token_hash=digest,
                    token_prefix=prefix,
                    scopes=scopes,
                    created_at=int(time.time()),
                    **kwargs,
                ).to_dict()
            )
            return {"Authorization": "Bearer " + token}

        both = mint(["workflows:scoped-sync:run", "workflows:scoped-sync:read"])
        payload = {"message": '{"reason":"scope regression"}', "stream": "false"}
        route = "/workflows/scoped-sync/runs"
        assert client.post(route, data=payload).status_code == (401 if selected else 404)
        invalid = {"Authorization": "Bearer agno_pat_unknown"}
        for path in (route, "/workflows/unknown/runs"):
            assert client.post(path, data=payload, headers=invalid).status_code == 401
            assert (
                client.get(path + "/" + str(uuid4()), headers=invalid, params={"session_id": str(uuid4())}).status_code
                == 401
            )
        for scopes in (DEFAULT_SERVICE_ACCOUNT_SCOPES, ["workflows:*:run"]):
            assert client.post(route, data=payload, headers=mint(scopes)).status_code == (200 if selected else 403)
        assert client.post(route, data=payload, headers=mint(["agent_os:admin"])).status_code == 200
        assert client.post(route, data=payload, headers=mint([])).status_code == 403
        response = client.post(route, data=payload, headers=both)
        assert response.status_code == 200, response.text
        run = response.json()
        poll = route + "/" + run["run_id"]
        assert client.get(poll, params={"session_id": run["session_id"]}, headers=both).status_code == 200
        assert client.get(poll, params={"session_id": str(uuid4())}, headers=both).status_code == 404
        params = {"session_id": run["session_id"]}
        assert client.get(poll, params=params, headers=mint(["workflows:scoped-sync:run"])).status_code == 403
        broad_reader = mint(["workflows:read"])
        assert client.get(poll, params=params, headers=broad_reader).status_code == (404 if selected else 403)
        reader = mint(["workflows:scoped-sync:read"])
        assert client.get(poll, params=params, headers=reader).status_code == 404  # different principal
        assert client.get(poll, params={**params, "user_id": "other"}, headers=both).status_code == 400
        for scopes in (["agents:scoped-sync:run"], ["workflows:another:run"], ["workflows:scoped-sync:read"]):
            assert client.post(route, data=payload, headers=mint(scopes)).status_code == 403
        for expiration in ({"expires_at": int(time.time()) - 1}, {"revoked_at": int(time.time()) - 1}):
            assert client.post(route, data=payload, headers=mint(["workflows:run"], **expiration)).status_code == 401
        assert client.post(route, data={**payload, "user_id": "spoofed"}, headers=both).status_code == 400
        assert (
            client.post(
                route,
                data={**payload, "user_id": "scheduler-owner"},
                headers={"Authorization": "Bearer internal-scoped-test"},
            ).status_code
            == 200
        )
        headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-03-26"}
        result = client.post(
            "/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        )
        assert result.status_code == 200 and "identity_echo" in result.text
        assert "run_workflow" not in result.text
        for ident in (2, 3):
            result = client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": ident,
                    "method": "tools/call",
                    "params": {"name": "identity_echo", "arguments": {}},
                },
            )
            assert result.status_code == 200 and "resolved-client" in result.text
    public.limiter.engine.dispose()


def test_selected_agents_and_teams_share_run_and_cancel_limits(engine):
    from agno.team import Team

    db = PostgresDb(db_engine=engine)
    agent = Agent(id="same")
    team = Team(id="same", members=[agent])
    public = PublicSurface(agents=[agent], teams=[team], limits={"run": RateLimit(1, 1), "cancel": RateLimit(1, 1)})
    app = AgentOS(
        id="shared-" + uuid4().hex[:8],
        db=db,
        agents=[agent],
        teams=[team],
        public=public,
        telemetry=False,
        auto_provision_dbs=False,
    ).get_app()
    with TestClient(app) as client:
        assert client.post("/teams/same/runs", data={"message": "hi", "user_id": "spoof"}).status_code == 400
        assert client.post("/agents/same/runs", data={"message": "hi", "user_id": "spoof"}).status_code == 429
        run_id = str(uuid4())
        response = client.post(f"/teams/same/runs/{run_id}/cancel")
        assert response.status_code in (200, 404), response.text
        assert client.post(f"/agents/same/runs/{run_id}/cancel").status_code == 429


@pytest.mark.parametrize("autocommit", [False, True])
async def test_public_limiter_on_transaction_pool(engine, autocommit):
    from agno.db.postgres import create_postgres_engine

    if not os.getenv("AGNO_PAGE_TEST_TRANSACTION_URL"):
        pytest.skip("requires a local PgBouncer transaction pool with wildcard routing")
    url = make_url(os.environ["AGNO_PAGE_TEST_TRANSACTION_URL"])
    assert url.host in ("localhost", "127.0.0.1", "::1")
    options = {"isolation_level": "AUTOCOMMIT"} if autocommit else {}
    pooled = create_postgres_engine(url.set(database=engine.url.database), pooler_mode="transaction", **options)
    try:
        app, public = application(pooled, "test-" + uuid4().hex)
        with TestClient(app) as client:
            assert client.get("/readyz").status_code == 200
            public.limiter.limits["run"] = RateLimit(10, 10, client_per_day=1, global_per_day=2)
            assert public.limiter.consume("run", client_id="first").allowed
            assert not (await public.limiter.aconsume("run", client_id="first")).allowed
            # The denied client's transaction must roll back its global increment.
            assert (await public.limiter.aconsume("run", client_id="second")).allowed
            assert not public.limiter.consume("run", client_id="third").allowed
    finally:
        pooled.dispose()


@pytest.mark.parametrize("managed", [False, True])
def test_private_background_workflow_and_revocation_across_replicas(engine, managed):
    import time

    import jwt

    from agno.os import QueueConfig
    from agno.os.authz import Authorization, Role, ServiceAccount

    key = "public-service-account-test-key-32-bytes"
    db = PostgresDb(db_engine=engine)
    if managed:
        import asyncio

        from agno.db.migrations.manager import MigrationManager

        db._get_table("service_accounts", create_table_if_not_found=True)
        asyncio.run(MigrationManager(db).up(table_type="service_accounts"))
    workflow = Workflow(
        id="sync-docs", name="Sync", input_schema=SyncInput, db=db, steps=[Step(name="sync", executor=sync_step)]
    )
    public = Agent(id="docs", telemetry=False)

    role = Role("docs-sync", ["workflows:sync-docs:run", "workflows:sync-docs:read"])
    hook = ServiceAccount("docs-sync-worker", role)

    def replica(account=hook):
        return AgentOS(
            id="deploy",
            db=db,
            agents=[public],
            workflows=[workflow],
            public=PublicSurface(agents=[public]),
            queue=QueueConfig(durable=True, poll_interval=0.05),
            user_isolation=True,
            telemetry=False,
            authorization=Authorization(
                roles=[Role("member", scopes=["agents:docs:run"]), account.role if account else role],
                service_accounts=[account] if managed and account else [],
                audit=True,
                verification_keys=[key],
                algorithm="HS256",
            ),
        ).get_app()

    admin = {
        "Authorization": "Bearer "
        + jwt.encode(
            {"sub": "operator", "scopes": ["agent_os:admin"], "exp": int(time.time()) + 300, "aud": "deploy"},
            key,
            algorithm="HS256",
        )
    }
    with TestClient(replica()) as first, TestClient(replica()) as second:
        if managed:
            path = f"/service-accounts/{hook._id}/tokens"
            issued = first.post(path, headers=admin, json={"name": "github-actions", "expires_in_days": 7})
            assert issued.status_code == 201, issued.text
            for stale in (None, ServiceAccount(hook.name, Role("previous", ["workflows:sync-docs:read"]))):
                with TestClient(replica(stale)):
                    account = first.get(f"/service-accounts/{hook._id}", headers=admin).json()
                    assert account["role"] == role.id
                    assert account["active_token_count"] == 1
        else:
            path = "/service-accounts"
            issued = first.post(
                "/service-accounts",
                headers=admin,
                json={
                    "name": "deployment",
                    "scopes": [{"scope": "workflows:sync-docs:run"}, {"scope": "workflows:sync-docs:read"}],
                },
            )
        assert issued.status_code == 201, issued.text
        headers = {"Authorization": "Bearer " + issued.json()["token"]}
        route = "/workflows/sync-docs/runs"
        fields = {"message": '{"reason":"deploy"}', "stream": "false", "background": "true"}
        result = second.post(route, headers=headers, data=fields)
        assert result.status_code == 202, result.text
        run = result.json()
        poll = route + "/" + run["run_id"]
        params = {"session_id": run["session_id"]}
        deadline = time.monotonic() + 15
        while True:
            status = second.get(poll, headers=headers, params=params)
            assert status.status_code == 200, status.text
            if status.json()["status"].lower() == "completed":
                break
            assert time.monotonic() < deadline, status.text
            time.sleep(0.05)
        assert status.json()["user_id"] == ("sa:docs-sync-worker" if managed else "sa:deployment")
        if managed:
            summary = first.get(f"/service-accounts/{hook._id}", headers=admin).json()
            assert summary["active_token_count"] == 1
            assert summary["last_used_at"] is not None
            assert summary["expires_at"] is None
            assert summary in first.get("/service-accounts?sort_by=last_used_at", headers=admin).json()["data"]

            from unittest.mock import patch

            async def started(ws, *args, **kwargs):
                await ws.send_json({"event": "started"})

            store = first.app.state.role_store
            with (
                patch("agno.os.router.handle_workflow_via_websocket", started),
                second.websocket_connect("/workflows/ws") as ws,
            ):
                assert ws.receive_json()["event"] == "connected"
                ws.send_json({"action": "authenticate", "token": issued.json()["token"]})
                assert ws.receive_json()["event"] == "authenticated"
                assert ws.receive_json()["user_id"] == "sa:docs-sync-worker"
                action = {"action": "start-workflow", "workflow_id": "sync-docs", "message": "go"}
                ws.send_json(action)
                assert ws.receive_json()["event"] == "started"
                store.set_role_scopes(role.id, ["workflows:run", "workflows:*:read"])
                ws.send_json(action)
                assert ws.receive_json()["error"] == "Insufficient permissions to run this workflow"
            refused = second.post(route, headers=headers, data=fields)
            assert refused.status_code == 403 and refused.json()["error"]["code"] == "access_denied"
            assert second.get(poll, headers=headers, params=params).status_code == 403
            decisions = [d for d in store.decisions() if d["actor"] == "sa:docs-sync-worker"]
            starts = [d for d in decisions if d["target"] == "POST " + route]
            assert sorted(d["action"] for d in starts) == ["access.allowed", "access.denied"]
            assert starts[0]["metadata"]["token"] and starts[0]["metadata"]["token"] == starts[1]["metadata"]["token"]
            assert any(d["action"] == "access.denied" and d["target"] == "GET " + poll for d in decisions)
            store.set_role_scopes(role.id, ["workflows:sync-docs:read"])
            assert second.post(route, headers=headers, data=fields).status_code == 403
            assert second.get(poll, headers=headers, params=params).status_code == 200
        if managed:
            rotated = first.post(path + "/" + issued.json()["id"] + "/rotate", headers=admin)
            assert rotated.status_code == 201
            assert rotated.json()["expires_at"] - rotated.json()["created_at"] == 7 * 86400
            issued = rotated
            headers = {"Authorization": "Bearer " + issued.json()["token"]}
            assert second.get(poll, headers=headers, params=params).status_code == 200
        assert first.delete(path + "/" + issued.json()["id"], headers=admin).status_code == 204
        assert second.get(poll, headers=headers, params=params).status_code == 401
        assert second.post(route, headers=headers, data=fields).status_code == 401


def test_replicas_use_migrated_credentials_together(engine):
    """Each replica has an independent pool and table cache, as on a rolling upgrade."""
    import asyncio
    from threading import Barrier

    from sqlalchemy import inspect

    from agno.os.authz import Authorization, Role, ServiceAccount

    schema = "upgrade_" + uuid4().hex[:8]
    role = Role("docs-sync", ["workflows:sync-docs:run", "workflows:sync-docs:read"])
    worker = ServiceAccount("docs-sync-worker", role)
    db = PostgresDb(db_engine=engine, db_schema=schema)
    db._create_all_tables()
    asyncio.run(worker._provision(db))
    assert not inspect(engine).has_table(db.authz_audit_table_name, schema=schema)
    from agno.db.migrations.manager import MigrationManager

    asyncio.run(MigrationManager(db).up(table_type="service_accounts"))
    replicas = []
    for _ in range(5):
        adapter = PostgresDb(db_engine=create_engine(engine.url), db_schema=schema)
        auth = Authorization(
            roles=[role],
            service_accounts=[worker],
            verification_keys=["test-only-issuer-key-for-upgrade-32"],
            algorithm="HS256",
        )
        replicas.append(AgentOS(id="upgrade", db=adapter, authorization=auth, telemetry=False).get_app())
    barrier = Barrier(len(replicas))

    def start(app):
        barrier.wait(timeout=30)
        with TestClient(app):
            assert app.state.service_account_verifier._credentials is not None

    with ThreadPoolExecutor(len(replicas)) as pool:
        list(pool.map(start, replicas))
    assert inspect(engine).has_table(db.authz_audit_table_name, schema=schema)
    assert inspect(engine).has_table("agno_service_account_tokens", schema=schema)


@pytest.mark.parametrize("use_async", [False, True])
async def test_migrate_custom_account_table(engine, use_async):
    from sqlalchemy import inspect

    from agno.db.migrations.manager import MigrationManager
    from agno.db.postgres import AsyncPostgresDb
    from agno.os.authz import Role, ServiceAccount

    schema = "credentials_" + uuid4().hex[:8]
    config = dict(db_schema=schema, service_accounts_table="workers")
    db = PostgresDb(db_engine=engine, **config)
    db._get_table("service_accounts", create_table_if_not_found=True)
    worker = ServiceAccount("old-worker", Role("sync", ["workflows:sync-docs:read"]))
    await worker._provision(db)
    with engine.begin() as conn:
        conn.exec_driver_sql(f"""UPDATE "{schema}".workers SET managed_by='retired'""")
        conn.exec_driver_sql(f'ALTER TABLE "{schema}".workers DROP COLUMN retired_at')
        conn.exec_driver_sql(f'ALTER TABLE "{schema}".workers DROP COLUMN role_id')
    db._invalidate_table_cache("workers")
    db.upsert_schema_version("workers", "3.3.0")
    adapter = AsyncPostgresDb(db_url=engine.url.render_as_string(hide_password=False), **config) if use_async else db
    try:
        manager = MigrationManager(adapter)
        await manager.up(table_type="service_accounts")
        await manager.up(table_type="service_accounts")
        inspector = inspect(engine)
        assert "role_id" in {c["name"] for c in inspector.get_columns("workers", schema=schema)}
        row = db.get_service_account(worker._id)
        assert row["managed_by"] == "deployment"
        assert row["retired_at"] is not None
        assert inspector.has_table("workers_tokens", schema=schema)
        assert inspector.has_table(db.authz_audit_table_name, schema=schema)
        assert inspector.get_foreign_keys("workers_tokens", schema=schema)[0]["referred_table"] == "workers"
        assert db.get_latest_schema_version("workers") == manager.latest_schema_version.public
    finally:
        if use_async:
            await adapter.close()


def feedback_app(engine, namespace, writes, client_id):
    from agno.models.message import MessageMetrics
    from agno.models.response import ModelResponse
    from agno.os import MCPConfig
    from agno.os.authz import Authorization
    from agno.os.public import (
        NotPublicRequestError,
        aconsume_public_limit,
        consume_public_limit,
        get_public_client_id,
    )
    from agno.run import RunContext
    from agno.team import Team

    from .test_public_authorization import KEY, AnswerModel

    class FeedbackModel(AnswerModel):
        """Call the tool once per run, then echo its result, including on streams."""

        def invoke(self, *args, **kwargs):
            last = kwargs["messages"][-1]
            response = ModelResponse(role="assistant", response_usage=MessageMetrics())
            if last.role == "tool":
                response.content = last.content
            else:
                response.tool_calls = [
                    {"id": "call_1", "type": "function", "function": {"name": "submit_feedback", "arguments": "{}"}}
                ]
            return response

    def record(decision):
        if not decision.allowed:
            return ToolResult(content=f"Retry in {decision.retry_after} seconds", is_error=True)
        writes.append(get_public_client_id())
        return ToolResult(content="Recorded")

    @tool
    def submit_feedback() -> ToolResult:
        """Record feedback."""
        return record(consume_public_limit("feedback"))

    @tool(name="submit_feedback")
    async def async_feedback() -> ToolResult:
        """Record feedback asynchronously."""
        return record(await aconsume_public_limit("feedback"))

    @tool(name="submit_feedback")
    def member_feedback(run_context: RunContext) -> ToolResult:
        """Record feedback. Signed-in users have no public quota."""
        try:
            decision = consume_public_limit("feedback")
        except NotPublicRequestError:
            if not run_context.user_id:
                raise
            writes.append(run_context.user_id)
            return ToolResult(content="Recorded for member")
        return record(decision)

    agent = Agent(id="chat", model=FeedbackModel(), tools=[submit_feedback], telemetry=False)
    members = Agent(id="members", model=FeedbackModel(), tools=[member_feedback], telemetry=False)
    async_agent = Agent(id="async", model=FeedbackModel(), tools=[async_feedback], telemetry=False)
    team = Team(id="team", members=[agent], model=FeedbackModel(), tools=[submit_feedback], telemetry=False)
    surface = PublicSurface(
        agents=[agent, async_agent, members],
        teams=[team],
        mcp=True,
        namespace=namespace,
        client_id=client_id,
        limits={"feedback": RateLimit(2, 20, client_per_day=2, global_per_day=20)},
    )
    server = AgentOS(
        id="mixed-os",
        agents=[agent, async_agent, members],
        teams=[team],
        db=PostgresDb(db_engine=engine),
        public=surface,
        mcp=MCPConfig(tools=[submit_feedback], default_tools=False, stateless=True),
        authorization=Authorization(verification_keys=[KEY], algorithm="HS256"),
        telemetry=False,
        auto_provision_dbs=False,
    )
    return TestClient(server.get_app(), base_url="http://localhost"), surface


def submit_chat(client, route="agents/chat", *, stream=False, headers=None):
    response = client.post(
        f"/{route}/runs", data={"message": "feedback", "stream": str(stream).lower()}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response.text if stream else response.json()["content"]


def submit_mcp(client, headers=None):
    response = client.post(
        "/mcp",
        headers={
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-03-26",
            **(headers or {}),
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "submit_feedback", "arguments": {}},
        },
    )
    assert response.status_code == 200, response.text
    return response.text


def test_chat_and_mcp_share_feedback_across_replicas(engine):
    import re

    from .test_public_authorization import auth

    namespace = "feedback-" + uuid4().hex
    writes = []
    first, surface = feedback_app(engine, namespace, writes, lambda request: "reader")
    second, replica = feedback_app(engine, namespace, writes, lambda request: "reader")
    other, _ = feedback_app(engine, namespace, writes, lambda request: "other")
    with first, second, other:
        assert submit_chat(first) == "Recorded"
        assert "Recorded" in submit_mcp(second, auth())
        assert re.fullmatch(r"Retry in [1-9]\d* seconds", submit_chat(first, "agents/async"))
        assert writes == ["reader", "reader"]
        assert not replica.limiter.consume("feedback", client_id="reader").allowed
        assert "Recorded" in submit_mcp(other)
        assert writes == ["reader", "reader", "other"]
        # Denials roll back their global increment. Tool calls never re-charge the transport.
        with engine.connect() as conn:
            counts = dict(
                conn.execute(
                    text("SELECT key, day_count FROM public.agno_public_limits WHERE key LIKE :pattern"),
                    {"pattern": namespace + ":%:global"},
                ).all()
            )
        assert counts == {f"{namespace}:run:global": 2, f"{namespace}:mcp:global": 2, f"{namespace}:feedback:global": 3}
        assert surface.limiter is not replica.limiter


def test_concurrent_agent_team_and_streaming_feedback(engine):
    namespace = "feedback-" + uuid4().hex
    writes = []
    first, _ = feedback_app(engine, namespace, writes, lambda request: None)
    second, _ = feedback_app(engine, namespace, writes, lambda request: None)
    isolated, _ = feedback_app(engine, namespace + "-other", writes, lambda request: None)
    with first, second, isolated:
        assert "Recorded" in submit_chat(first, "agents/async", stream=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            chat = pool.submit(submit_chat, first)
            team = pool.submit(submit_chat, second, "teams/team")
            results = [chat.result(), team.result()]
        assert results.count("Recorded") == 1
        assert sum(result.startswith("Retry in ") for result in results) == 1
        assert writes == ["unknown", "unknown"]
        assert submit_chat(isolated, "teams/team") == "Recorded"


def test_only_admitted_rest_calls_grant_public_tool_quota(engine):
    from .test_public_authorization import _mint_token, auth

    writes = []
    client, _ = feedback_app(engine, "feedback-" + uuid4().hex, writes, lambda request: "reader")
    with client:
        assert "active PublicSurface request" in submit_chat(client, headers=auth())
        assert writes == []
        service_token = _mint_token(PostgresDb(db_engine=engine), ["agents:chat:run"])
        assert submit_chat(client, headers=auth(service_token)) == "Recorded"
        assert submit_chat(client) == "Recorded"
        assert writes == ["reader", "reader"]


def test_signed_in_users_can_skip_the_public_quota(engine):
    from .test_public_authorization import auth

    writes = []
    client, _ = feedback_app(engine, "feedback-" + uuid4().hex, writes, lambda request: "reader")
    with client:
        assert [submit_chat(client, "agents/members") for _ in range(2)] == ["Recorded"] * 2
        assert submit_chat(client, "agents/members").startswith("Retry in ")
        assert submit_chat(client, "agents/members", headers=auth()) == "Recorded for member"
        assert writes == ["reader", "reader", "operator"]
