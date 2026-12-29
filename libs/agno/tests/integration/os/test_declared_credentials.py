"""External credentials and internal work share a declared identity and its live role."""

import asyncio
import time
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.db.migrations.manager import MigrationManager
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS
from agno.os.authz import Authorization, Role, ServiceAccount
from agno.os.service_accounts import areconcile_service_accounts, reconcile_service_accounts
from agno.workflow import Step, StepInput, StepOutput, Workflow

KEY = "deployment-credentials-test-only-32-bytes"
SCOPES = ["workflows:sync-docs:run", "workflows:sync-docs:read"]
ROUTE = "/workflows/sync-docs/runs"
FIELDS = {"message": "hello", "stream": "false"}


def bearer(secret):
    return {"Authorization": "Bearer " + secret}


def signed(scopes):
    return bearer(
        jwt.encode(
            {"sub": "operator", "scopes": scopes, "aud": "docs", "exp": int(time.time()) + 300}, KEY, algorithm="HS256"
        )
    )


def admin_headers():
    return signed(["agent_os:admin"])


def sync_docs(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Done")


def server(
    db,
    *,
    declared=True,
    scheduler=False,
    role_id="sync",
    auto_provision=True,
    auth_db=None,
    audit=True,
    name="docs-sync-worker",
    deployment_id="docs",
    extra_accounts=(),
    enable_scheduler=False,
):
    role = Role(role_id, SCOPES)
    account = ServiceAccount(name, role)
    auth = Authorization(
        roles=[role],
        service_accounts=[account, *extra_accounts] if declared else [],
        scheduler_service_account=account if scheduler else None,
        verification_keys=[KEY],
        audience="docs",
        algorithm="HS256",
        audit=audit,
        db=auth_db,
    )
    workflow = Workflow(id="sync-docs", name="Sync docs", steps=[Step(name="sync", executor=sync_docs)], db=db)
    os = AgentOS(
        id=deployment_id,
        db=db,
        authorization=auth,
        workflows=[workflow],
        user_isolation=True,
        telemetry=False,
        auto_provision_dbs=auto_provision,
        scheduler=enable_scheduler,
    )
    return os.get_app(), auth, "/service-accounts/" + account._id


def issue(client, path, name="github-actions"):
    response = client.post(path + "/tokens", json={"name": name}, headers=admin_headers())
    assert response.status_code == 201, response.text
    assert "no-store" in response.headers["cache-control"]
    return response.json()


@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
def test_declared_credentials(tmp_path, adapter, caplog):
    def replica():
        return server(adapter(db_file=str(tmp_path / "credentials.db")))

    app, auth, path = replica()
    with TestClient(app) as client:
        assert client.get(path, headers=admin_headers()).json()["role"] == "sync"
        assert client.get(path + "/tokens", headers=admin_headers()).json()["data"] == []
        for headers in [{}, signed(["service_accounts:write"])]:
            assert client.post(path + "/tokens", headers=headers, json={"name": "ci"}).status_code in (401, 403)
        for fields in ({"scopes": ["agent_os:admin"]}, {"role": "other"}, {"expires_in_days": 0}):
            assert (
                client.post(path + "/tokens", headers=admin_headers(), json={"name": "ci", **fields}).status_code == 422
            )
        first = issue(client, path)
        second = issue(client, path, "other")
        headers = bearer(first["token"])
        assert client.post(path + "/tokens", headers=headers, json={"name": "ci"}).status_code == 403
        assert client.post(path + "/tokens", headers=admin_headers(), json={"name": first["name"]}).status_code == 409
        response = client.post(ROUTE, data=FIELDS, headers=headers)
        assert response.status_code == 200, response.text
        run = response.json()
        assert run["user_id"] == "sa:docs-sync-worker"
        decisions = [d for d in client.portal.call(auth.adecisions) if d["actor"] == run["user_id"]]
        assert sorted((d["action"], d["target"]) for d in decisions) == [
            ("access.allowed", "POST " + ROUTE),
            ("access.denied", "POST " + path + "/tokens"),
        ]
        assert first["token"] not in str(decisions)
        assert decisions[0]["metadata"]["token"]
        assert decisions[0]["metadata"]["token"] == decisions[1]["metadata"]["token"]
        poll = ROUTE + "/" + run["run_id"]
        params = {"session_id": run["session_id"]}
        assert client.get(poll, params=params, headers=bearer(second["token"])).status_code == 200
        token_path = path + "/tokens/" + first["id"]
        assert (
            client.delete("/service-accounts/unknown/tokens/" + first["id"], headers=admin_headers()).status_code == 404
        )
        replacement = client.post(token_path + "/rotate", json={"expires_in_days": 1}, headers=admin_headers())
        assert replacement.status_code == 201, replacement.text
        rotated = replacement.json()
        assert rotated["rotated_from_id"] == first["id"]
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
        assert client.post(token_path + "/rotate", json={}, headers=admin_headers()).status_code == 409
        headers = bearer(rotated["token"])
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
        assert client.delete(path + "/tokens/" + second["id"], headers=admin_headers()).status_code == 204
        assert client.post(ROUTE, data=FIELDS, headers=bearer(second["token"])).status_code == 401
        assert client.get(path, headers=admin_headers()).json()["revoked_at"] is None
        listing = client.get(path + "/tokens", headers=admin_headers())
        assert len(listing.json()["data"]) == 3 and "token_hash" not in listing.text
        assert any(item["last_used_at"] for item in listing.json()["data"])
        audit = client.get("/authz/audit", headers=admin_headers())
        assert audit.status_code == 200, audit.text
        for action in ("token_created", "token_rotated", "token_revoked"):
            assert action in audit.text
        for item in (first, second, rotated):
            assert item["token"] not in listing.text + audit.text + caplog.text
        for disabled, code in ((True, 401), (False, 200)):
            assert client.patch(path, json={"disabled": disabled}, headers=admin_headers()).status_code == 204
            assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == code
        client.portal.call(auth.aset_role_scopes, "sync", [SCOPES[1]])
        assert client.get(poll, params=params, headers=headers).status_code == 200
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 403
        client.portal.call(auth.aset_role_scopes, "sync", [])
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 403

    app, auth, path = replica()
    with TestClient(app) as client:
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 403
        client.portal.call(auth.aset_role_scopes, "sync", ["workflows:run", ("workflows:sync-docs:run", "deny")])
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 403
        client.portal.call(auth.aset_role_scopes, "sync", SCOPES)
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
        for privileged in ("agent_os:admin", "service_accounts:write", "service_accounts:delete"):
            client.portal.call(auth.aset_role_scopes, "sync", [privileged, *SCOPES])
            assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
            assert client.post(path + "/tokens", headers=admin_headers(), json={"name": "bad"}).status_code == 403
        client.portal.call(auth.aset_role_scopes, "sync", SCOPES)
        assert client.delete(path, headers=admin_headers()).status_code == 204
        assert all(
            item["status"] == "revoked" for item in client.get(path + "/tokens", headers=admin_headers()).json()["data"]
        )
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401


@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
def test_stale_replica_cannot_change_bindings(tmp_path, adapter):
    def replica(**kwargs):
        return server(adapter(db_file=str(tmp_path / "shared.db")), **kwargs)[0]

    current, _, path = server(adapter(db_file=str(tmp_path / "shared.db")), role_id="current")
    with TestClient(current) as client:
        headers = bearer(issue(client, path)["token"])
        for stale in (replica(declared=False), replica(role_id="previous")):
            with TestClient(stale) as old:
                assert old.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
                summary = client.get(path, headers=admin_headers()).json()
                assert summary["role"] == "current"
                assert summary["last_used_at"] is None
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
    with TestClient(replica(role_id="current")) as restarted:
        assert restarted.post(ROUTE, data=FIELDS, headers=headers).status_code == 200


@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
def test_rotation_and_account_summary(tmp_path, adapter):
    unused = ServiceAccount("unused", Role("sync", SCOPES))
    app, _, path = server(adapter(db_file=str(tmp_path / "summary.db")), extra_accounts=[unused])
    with TestClient(app) as client:
        assert client.get(path, headers=admin_headers()).json()["active_token_count"] == 0
        other = issue(client, path, "other")
        assert other["expires_at"] - other["created_at"] == 90 * 86400
        token = client.post(path + "/tokens", headers=admin_headers(), json={"name": "ci", "expires_in_days": 7}).json()
        assert client.post(ROUTE, data=FIELDS, headers=bearer(token["token"])).status_code == 200
        used = next(
            row["last_used_at"]
            for row in client.get(path + "/tokens", headers=admin_headers()).json()["data"]
            if row["name"] == "ci"
        )
        assert used is not None
        for kwargs, days in [({"json": {}}, 7), ({}, 7), ({"json": {"expires_in_days": 3}}, 3)]:
            response = client.post(path + "/tokens/" + token["id"] + "/rotate", headers=admin_headers(), **kwargs)
            assert response.status_code == 201, response.text
            token = response.json()
            assert token["expires_at"] - token["created_at"] == days * 86400
        detail = client.get(path, headers=admin_headers()).json()
        listed = client.get("/service-accounts?sort_by=last_used_at", headers=admin_headers()).json()["data"]
        assert detail in listed
        first_page = client.get("/service-accounts?sort_by=last_used_at&limit=1", headers=admin_headers()).json()
        assert first_page["data"] == [detail]
        assert first_page["meta"]["total_count"] == 2
        assert detail["last_used_at"] == used
        assert detail["active_token_count"] == 2
        assert detail["expires_at"] is None
        assert client.delete(path + "/tokens/" + token["id"], headers=admin_headers()).status_code == 204
        assert client.get(path, headers=admin_headers()).json()["active_token_count"] == 1


@pytest.mark.parametrize("change", ["scheduler", "remove", "rename"])
def test_retire_or_reserve_identity(tmp_path, change):
    db = SqliteDb(db_file=str(tmp_path / "account.db"))
    app, _, path = server(db)
    with TestClient(app) as client:
        token = issue(client, path)
        headers = bearer(token["token"])
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
        new, _, _ = server(
            db,
            declared=change != "remove",
            scheduler=change == "scheduler",
            name="new-worker" if change == "rename" else "docs-sync-worker",
        )
        with TestClient(new) as updated:
            updated.portal.call(areconcile_service_accounts, new)
            assert updated.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
            assert updated.post(path + "/tokens", headers=admin_headers(), json={"name": "another"}).status_code in (
                403,
                404,
            )
            assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
    restored, _, _ = server(db)
    with TestClient(restored) as client:
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401


@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
def test_retirement_preserves_ownership_and_suspension(tmp_path, adapter):
    db = adapter(db_file=str(tmp_path / "lifecycle.db"))
    app, _, path = server(db)
    with TestClient(app) as client:
        old = bearer(issue(client, path)["token"])
        assert client.patch(path, headers=admin_headers(), json={"disabled": True}).status_code == 204
        disabled = client.get(path, headers=admin_headers()).json()["disabled_at"]
        assert disabled is not None

    removed, auth, _ = server(db, declared=False)
    with TestClient(removed) as client:
        client.portal.call(areconcile_service_accounts, removed)
        client.portal.call(areconcile_service_accounts, removed)
        row = client.get(path, headers=admin_headers()).json()
        assert row["managed_by"] == "deployment"
        assert row["retired_at"] is not None
        assert row["disabled_at"] == disabled
        assert row["revoked_at"] is None
        assert row["active_token_count"] == 0
        events = client.portal.call(auth.audit_sink.aread)
        assert len([e for e in events if e["action"] == "service_account.retired"]) == 1

    restored, _, _ = server(db)
    with TestClient(restored) as client:
        assert client.patch(path, headers=admin_headers(), json={"disabled": False}).status_code == 409
        assert client.post(path + "/tokens", headers=admin_headers(), json={"name": "new"}).status_code == 409
        client.portal.call(areconcile_service_accounts, restored)
        row = client.get(path, headers=admin_headers()).json()
        assert row["retired_at"] is None
        assert row["disabled_at"] == disabled
        assert client.patch(path, headers=admin_headers(), json={"disabled": False}).status_code == 204
        assert client.post(ROUTE, data=FIELDS, headers=old).status_code == 401
        assert client.post(ROUTE, data=FIELDS, headers=bearer(issue(client, path)["token"])).status_code == 200


def test_migrate_retired_owner_with_current_version_stamp(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "retired.db"))
    app, _, path = server(db)
    with TestClient(app) as client:
        issue(client, path)
    removed, _, _ = server(db, declared=False)
    with TestClient(removed) as client:
        client.portal.call(areconcile_service_accounts, removed)
    name = db.service_accounts_table_name
    with db.db_engine.begin() as conn:
        conn.exec_driver_sql(f"""UPDATE "{name}" SET managed_by='retired' WHERE retired_at IS NOT NULL""")
        conn.exec_driver_sql(f'ALTER TABLE "{name}" DROP COLUMN retired_at')
        conn.exec_driver_sql(
            f"""UPDATE "{db.authz_audit_table_name}" SET created_at=123 WHERE action='service_account.retired'"""
        )
    db._invalidate_table_cache(name)
    manager = MigrationManager(db)
    assert db.get_latest_schema_version(name) == manager.latest_schema_version.public
    asyncio.run(manager.up(table_type="service_accounts"))
    asyncio.run(manager.up(table_type="service_accounts"))
    restored, auth, _ = server(db)
    with TestClient(restored) as client:
        row = client.get(path, headers=admin_headers()).json()
        assert row["managed_by"] == "deployment"
        assert row["retired_at"] == 123
        assert client.portal.call(auth.service_accounts["docs-sync-worker"]._status, db) == "disabled"
        assert client.post(path + "/tokens", headers=admin_headers(), json={"name": "new"}).status_code == 409


def _legacy_accounts(db):
    """Simulate a pre-credential account table, including its version stamp."""
    db._get_table("service_accounts", create_table_if_not_found=True)
    with db.db_engine.begin() as conn:
        for key in ("managed_by", "role_id", "deployment_id", "disabled_at", "retired_at"):
            conn.exec_driver_sql(f'ALTER TABLE "{db.service_accounts_table_name}" DROP COLUMN {key}')
    db._invalidate_table_cache(db.service_accounts_table_name)
    db.upsert_schema_version(db.service_accounts_table_name, "3.3.0")


def test_migrate_legacy_and_expire_one_credential(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import inspect, select

    from agno.db.schemas.service_accounts import ServiceAccount as Record
    from agno.os.service_accounts import generate_token

    db = SqliteDb(db_file=str(tmp_path / "upgrade.db"))
    _legacy_accounts(db)
    secret, digest, prefix = generate_token()
    legacy = Record(id=str(uuid4()), name="legacy", token_hash=digest, token_prefix=prefix, scopes=SCOPES)
    db.create_service_account(legacy.to_dict())
    assert "role_id" not in {c["name"] for c in inspect(db.db_engine).get_columns(db.service_accounts_table_name)}
    app, _, path = server(db)
    with TestClient(app) as client:
        assert client.post(ROUTE, data=FIELDS, headers=bearer(secret)).status_code == 200
        response = client.get(path + "/tokens", headers=admin_headers())
        assert response.status_code == 500
        assert response.json()["error_id"] == "migration_required_error"
    assert "role_id" not in {c["name"] for c in inspect(db.db_engine).get_columns(db.service_accounts_table_name)}
    assert not inspect(db.db_engine).has_table("agno_service_account_tokens")

    asyncio.run(MigrationManager(db).up(table_type="service_accounts"))
    app, auth, path = server(db)
    with TestClient(app) as client:
        assert client.post(ROUTE, data=FIELDS, headers=bearer(secret)).status_code == 200
        assert any(d["actor"] == "sa:legacy" and d["target"] == "POST " + ROUTE for d in auth.decisions())
        assert (
            client.post(
                "/service-accounts/" + legacy.id + "/tokens", headers=admin_headers(), json={"name": "ci"}
            ).status_code
            == 404
        )
        expired = issue(client, path)
        table = app.state.service_account_verifier._credentials.tokens
        with db.db_engine.begin() as conn:
            row = conn.execute(select(table)).mappings().one()
            assert expired["token"] not in str(row)
            conn.execute(table.update().values(expires_at=int(time.time()) - 1))
        assert client.post(ROUTE, data=FIELDS, headers=bearer(expired["token"])).status_code == 401
        assert client.get(path + "/tokens", headers=admin_headers()).json()["data"][0]["status"] == "expired"
        assert client.get(path, headers=admin_headers()).json()["active_token_count"] == 0
        legacy_row = client.get("/service-accounts/" + legacy.id, headers=admin_headers()).json()
        assert legacy_row["active_token_count"] is None
        assert legacy_row["token_prefix"] == legacy.token_prefix
        current = issue(client, path, "rotate")

        def rotate(_):
            return client.post(path + "/tokens/" + current["id"] + "/rotate", headers=admin_headers(), json={})

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(rotate, range(2)))
        assert sorted(r.status_code for r in responses) == [201, 409]
        active = next(r.json() for r in responses if r.status_code == 201)
        assert client.delete(path + "/tokens/" + active["id"], headers=admin_headers()).status_code == 204
        worker = auth.service_accounts["docs-sync-worker"]
        client.portal.call(worker._require_dispatch, db, auth.provider, ["workflows:run"], "workflows", "sync-docs")
        assert client.post(ROUTE, data=FIELDS, headers=bearer(secret)).status_code == 200


def test_role_reassignment_and_socket_revocation(tmp_path):
    from unittest.mock import patch

    from agno.run.authorization import current_authorization

    db = SqliteDb(db_file=str(tmp_path / "deploy.db"))
    old, old_auth, path = server(db)
    with TestClient(old) as first:
        issued = issue(first, path)
        headers = bearer(issued["token"])
        changed, new_auth, _ = server(db, role_id="new-sync")
        with TestClient(changed) as client:
            assert first.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
            assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
            client.portal.call(areconcile_service_accounts, changed)
            client.portal.call(areconcile_service_accounts, changed)
            changes = [e for e in new_auth.audit_sink.read() if e["action"] == "service_account.role_changed"]
            assert len(changes) == 1
            assert changes[0]["target"] == issued["service_account_id"]
            assert changes[0]["before"] == [{"role": "sync"}]
            assert changes[0]["after"] == [{"role": "new-sync"}]
            account = old_auth.service_accounts["docs-sync-worker"]
            assert first.portal.call(account._status, db) == "unavailable"
            assert first.post("/service-accounts/reconcile", headers=admin_headers()).status_code in (404, 405)
            assert first.post(path + "/tokens", headers=admin_headers(), json={"name": "stale"}).status_code == 409
            assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
            assert first.post(ROUTE, data=FIELDS, headers=headers).status_code == 401

            async def capture(ws, *args, **kwargs):
                authority = current_authorization()
                assert authority.context.roles == ["new-sync"]
                assert authority.snapshot()["service_account_credential"] == issued["id"]
                assert issued["token"] not in str(authority.snapshot())
                await ws.send_json({"event": "started"})

            with (
                patch("agno.os.router.handle_workflow_via_websocket", capture),
                client.websocket_connect("/workflows/ws") as ws,
            ):
                assert ws.receive_json()["event"] == "connected"
                ws.send_json({"action": "authenticate", "token": issued["token"]})
                assert ws.receive_json()["event"] == "authenticated"
                assert ws.receive_json()["user_id"] == "sa:docs-sync-worker"
                action = {"action": "start-workflow", "workflow_id": "sync-docs", "message": "go"}
                ws.send_json(action)
                assert ws.receive_json()["event"] == "started"
                assert client.delete(path + "/tokens/" + issued["id"], headers=admin_headers()).status_code == 204
                ws.send_json(action)
                assert ws.receive_json()["error"] == "Insufficient permissions to run this workflow"
                decisions = [d for d in new_auth.decisions() if d["target"] == "WS " + ROUTE]
                assert sorted(d["action"] for d in decisions) == ["access.allowed", "access.denied"]


def test_first_explicit_id_preserves_credentials_and_rejects_conflicts(tmp_path):
    def replica(deployment_id, **kwargs):
        return server(SqliteDb(db_file=str(tmp_path / "accounts.db")), deployment_id=deployment_id, **kwargs)

    app, _, path = replica(None)
    with TestClient(app) as client:
        headers = bearer(issue(client, path)["token"])

    # Changing the binding at the same time makes ownership ambiguous.
    with pytest.raises(ValueError, match="unnamed"), TestClient(replica("docs", role_id="other")[0]):
        pass
    with TestClient(replica("docs")[0]) as client:
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
        issue(client, path, "another")
    with pytest.raises(ValueError, match="belongs to AgentOS 'docs'"), TestClient(replica("other")[0]):
        pass
    app, auth, _ = replica("docs")
    with TestClient(app) as client:
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
        assert not any(e["action"] == "service_account.role_changed" for e in auth.audit_sink.read())
        assert client.delete(path, headers=admin_headers()).status_code == 204


@pytest.mark.parametrize("revoked", [False, True])
def test_first_id_preserves_retirement_and_revocation(tmp_path, revoked):
    db = SqliteDb(db_file=str(tmp_path / "adoption.db"))
    other = ServiceAccount("other-worker", Role("sync", SCOPES))
    other_path = "/service-accounts/" + other._id
    app, _, path = server(db, deployment_id=None, extra_accounts=[other])
    with TestClient(app) as client:
        active = bearer(issue(client, path)["token"])
        old = bearer(issue(client, other_path)["token"])
        if revoked:
            assert client.delete(other_path, headers=admin_headers()).status_code == 204
    if not revoked:
        with TestClient(server(db, deployment_id=None)[0]) as client:
            client.portal.call(areconcile_service_accounts, client.app)
    with TestClient(server(db, extra_accounts=[other] if revoked else [])[0]) as client:
        assert client.post(ROUTE, data=FIELDS, headers=active).status_code == 200
    with TestClient(server(db, extra_accounts=[other])[0]) as client:
        assert client.post(ROUTE, data=FIELDS, headers=old).status_code == 401
        history = client.get(other_path + "/tokens", headers=admin_headers()).json()["data"]
        assert [entry["status"] for entry in history] == ["revoked"]
        if revoked:
            assert client.delete(other_path, headers=admin_headers()).status_code == 204
        else:
            client.portal.call(areconcile_service_accounts, client.app)
            issue(client, other_path, "replacement")


def test_first_id_after_disabling_scheduler(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "scheduler.db"))
    app, _, path = server(db, deployment_id=None, enable_scheduler=True)
    with TestClient(app) as client:
        headers = bearer(issue(client, path)["token"])
    with TestClient(server(db, deployment_id=None)[0]):
        pass
    with TestClient(server(db)[0]) as client:
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
    # Re-enabling the scheduler must find its original reservation under the new ID.
    with TestClient(server(db, enable_scheduler=True)[0]) as client:
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200


def test_shared_account_table_refuses_unnamed_adoption(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "shared.db"))
    with TestClient(server(db, deployment_id="other", name="other-worker")[0]):
        pass
    app, _, path = server(db, deployment_id=None)
    with TestClient(app) as client:
        headers = bearer(issue(client, path)["token"])
        with pytest.raises(ValueError, match="unnamed"), TestClient(server(db)[0]):
            pass
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("trust_scopes", [True, False])
async def test_declared_role_can_schedule_and_dispatch_its_workflow(tmp_path, trust_scopes):
    from httpx import ASGITransport, AsyncClient

    from agno.exceptions import InputCheckError
    from agno.os.authz.run_context import _check_job_credential, restore_authorization
    from agno.run.authorization import AUTHORIZATION_KEY

    db = SqliteDb(db_file=str(tmp_path / "schedule.db"))

    def replica(role_id):
        role = Role(role_id, [*SCOPES, "schedules:write"])
        worker = ServiceAccount("docs-sync-worker", role)
        auth = Authorization(
            roles=[role, Role("admin", ["agent_os:admin"])],
            service_accounts=[worker],
            verification_keys=[KEY],
            algorithm="HS256",
            trust_token_scopes=trust_scopes,
        ).seed(admin="operator")
        workflow = Workflow(id="sync-docs", name="Sync docs", steps=[Step(name="sync", executor=sync_docs)], db=db)
        app = AgentOS(
            id="docs",
            db=db,
            workflows=[workflow],
            authorization=auth,
            telemetry=False,
            scheduler=True,
            scheduler_base_url="http://test",
        ).get_app()
        return app, worker

    app, worker = replica("sync")
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        path = f"/service-accounts/{worker._id}/tokens"
        issued = (await client.post(path, headers=admin_headers(), json={"name": "ci"})).json()
        headers = bearer(issued["token"])
        body = {"name": "sync", "endpoint": ROUTE, "payload": {"message": "tick"}}
        denied = await client.post("/schedules", headers=headers, json=dict(body, endpoint="/workflows/other/runs"))
        assert denied.status_code == 403
        created = await client.post("/schedules", headers=headers, json=body)
        assert created.status_code == 201, created.text
        row = db.get_schedule(created.json()["id"])

    # Dispatch after a restart with the same account assigned to a different role.
    app, _ = replica("new-sync")
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        await areconcile_service_accounts(app)
        job = {"component_type": "workflow", "component_id": "sync-docs"}
        authority = restore_authorization(app, row["payload"][AUTHORIZATION_KEY])
        assert authority.context.roles == ["sync"]
        await _check_job_credential(app, authority, job)
        assert authority.context.roles == ["new-sync"]
        executor = app.state.scheduler_executor
        executor._client = client
        executor.poll_interval = 0.01
        assert (await executor.execute(row, db, release_schedule=False))["status"] == "success"
        store = app.state.role_store
        await store.aset_role_scopes("new-sync", ["workflows:sync-docs:read"])
        with pytest.raises(InputCheckError):
            await _check_job_credential(app, authority, job)
        assert (await executor.execute(row, db, release_schedule=False))["status_code"] == 403
        await store.aset_role_scopes("new-sync", SCOPES)
        assert (await client.delete(path + "/" + issued["id"], headers=admin_headers())).status_code == 204
        assert (await executor.execute(row, db, release_schedule=False))["status_code"] == 403


def test_upgrade_without_schema_permissions(tmp_path, monkeypatch):
    from sqlalchemy.exc import ProgrammingError

    class InsufficientPrivilege(Exception):
        sqlstate = "42501"

    def denied(*args):
        raise ProgrammingError("CREATE TABLE", {}, InsufficientPrivilege())

    db = SqliteDb(db_file=str(tmp_path / "restricted.db"))
    monkeypatch.setattr("agno.db.sql.service_account_tokens._prepare_tables", denied)
    app, auth, path = server(db)
    with TestClient(app) as client:
        client.portal.call(auth.service_accounts["docs-sync-worker"]._require_active, db)
        assert client.get(path + "/tokens", headers=admin_headers()).status_code == 503


def test_tokenless_upgrade_and_explicit_migration(tmp_path):
    from sqlalchemy import inspect

    file = tmp_path / "tokenless.db"
    db = SqliteDb(db_file=str(file))
    _legacy_accounts(db)
    app, auth, path = server(db, auto_provision=False, audit=False)
    with TestClient(app) as client:
        account = auth.service_accounts["docs-sync-worker"]
        client.portal.call(account._require_active, db)
        detail = client.get(path, headers=admin_headers()).json()
        assert detail == client.get("/service-accounts", headers=admin_headers()).json()["data"][0]
        assert (detail["managed_by"], detail["role"]) == ("deployment", "sync")
        listed = client.get("/service-accounts?include_revoked=false", headers=admin_headers()).json()
        assert listed["data"] == [detail]
        response = client.post(path + "/tokens", headers=admin_headers(), json={"name": "ci"})
        assert response.status_code == 500
        assert response.json()["error_id"] == "migration_required_error"
        assert not inspect(db.db_engine).has_table("agno_service_account_tokens")
        assert "managed_by" not in {
            c["name"] for c in inspect(db.db_engine).get_columns(db.service_accounts_table_name)
        }

    asyncio.run(MigrationManager(db).up(table_type="service_accounts"))
    asyncio.run(MigrationManager(db).up(table_type="service_accounts"))
    migrated, _, _ = server(SqliteDb(db_file=str(file)), auto_provision=False, audit=False)
    with TestClient(migrated) as client:
        headers = bearer(issue(client, path)["token"])
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200


@pytest.mark.parametrize("sink", ["same", "same-file", "separate", "custom"])
def test_audit_delivery(tmp_path, sink):
    from agno.os.authz.audit import AuditSink

    events = []

    class Capture(AuditSink):
        def record(self, event):
            events.append(event.to_dict())

    db = SqliteDb(db_file=str(tmp_path / "app.db"))
    auth_db = SqliteDb(db_file=str(tmp_path / "roles.db")) if sink == "separate" else None
    if sink == "same-file":
        auth_db = SqliteDb(db_file=str(tmp_path / "app.db"))
    app, _, path = server(db, auth_db=auth_db, audit=Capture() if sink == "custom" else True)
    with TestClient(app) as client:
        created = issue(client, path)
        assert client.post(path + "/tokens", headers=admin_headers(), json={"name": created["name"]}).status_code == 409
        rotated = client.post(path + "/tokens/" + created["id"] + "/rotate", headers=admin_headers()).json()
        assert client.delete(path + "/tokens/" + rotated["id"], headers=admin_headers()).status_code == 204
        records = events if sink == "custom" else client.get("/authz/audit", headers=admin_headers()).json()["data"]
        for action in ("token_created", "token_rotated", "token_revoked"):
            assert sum(r["action"] == "service_account." + action for r in records) == 1
        assert created["token"] not in str(records)
        assert rotated["token"] not in str(records)


def test_delegated_authority_keeps_credential(tmp_path):
    from types import SimpleNamespace

    from starlette.requests import Request

    from agno.company.execution import _ExecutorAuthorization
    from agno.exceptions import InputCheckError
    from agno.os.auth import _acaller_is_approval_admin
    from agno.os.authz.run_context import _check_job_credential, request_authorization, restore_authorization
    from agno.os.routers.company.runs import _StartCaller
    from agno.os.routers.run_permissions import _require_endpoint_permission
    from agno.os.scopes import get_default_scope_mappings
    from agno.os.service_accounts import authenticate_service_account_request
    from agno.registry._reserved import RESERVED_MANAGER_IDS
    from agno.run.authorization import _tool_authorization, authorization_scope

    app, auth, path = server(SqliteDb(db_file=str(tmp_path / "delegate.db")))
    with TestClient(app) as client:
        token = issue(client, path)
        verifier = app.state.service_account_verifier

        async def authorize():
            request = Request({"type": "http", "app": app, "method": "POST", "path": ROUTE, "headers": []})
            error = await authenticate_service_account_request(
                request,
                token["token"],
                verifier=verifier,
                scope_mappings=get_default_scope_mappings(),
                admin_scope=None,
            )
            assert error is None
            await _require_endpoint_permission(request, ROUTE, "POST", action="accept")
            assert not await _acaller_is_approval_admin(request, request.state.scopes)
            await auth.aset_role_scopes("sync", [*SCOPES, "approvals:write"])
            assert await _acaller_is_approval_admin(request, request.state.scopes)
            return request_authorization(request)

        authority = client.portal.call(authorize)
        job = {"component_type": "workflow", "component_id": "sync-docs"}
        caller = _StartCaller.for_authority(app, authority, authority.context.principal_id)
        func = SimpleNamespace(
            _agent=SimpleNamespace(id=next(iter(RESERVED_MANAGER_IDS))), _team=None, _run_context=None
        )
        with authorization_scope(lambda: authority), _tool_authorization(func) as manager:
            for original in (authority, manager, caller.authorization(), _ExecutorAuthorization(authority)):
                snapshot = original.snapshot()
                assert token["token"] not in str(snapshot)
                assert snapshot["service_account_credential"] == token["id"]
                restored = restore_authorization(app, snapshot)
                assert restored.context._credential_id == token["id"]
                client.portal.call(_check_job_credential, app, restored, job)
                with pytest.raises(InputCheckError):
                    client.portal.call(_check_job_credential, app, restored, dict(job, component_id="different"))
        assert client.delete(path + "/tokens/" + token["id"], headers=admin_headers()).status_code == 204

        with pytest.raises(InputCheckError):
            client.portal.call(_check_job_credential, app, restored, job)


async def test_async_migration_provisions_missing_tables_at_current_parent_version(tmp_path):
    from sqlalchemy import inspect

    file = str(tmp_path / "current.db")
    db = AsyncSqliteDb(db_file=file, service_accounts_table="workers")
    try:
        await db._get_table("service_accounts", create_table_if_not_found=True)
        manager = MigrationManager(db)
        assert await db.get_latest_schema_version("workers") == manager.latest_schema_version.public
        await manager.up(table_type="service_accounts")
        await manager.up(table_type="service_accounts")
        async with db.db_engine.connect() as conn:
            assert await conn.run_sync(lambda sync: inspect(sync).has_table("workers_tokens"))
    finally:
        await db.close()


@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
def test_existing_parent_requires_explicit_token_migration(tmp_path, adapter):
    from sqlalchemy import inspect

    from agno.exceptions import MigrationRequiredError

    file = str(tmp_path / "existing.db")
    db = SqliteDb(db_file=file)
    db._get_table("service_accounts", create_table_if_not_found=True)
    app, _, path = server(adapter(db_file=file))
    with TestClient(app) as client:
        response = client.get(path + "/tokens", headers=admin_headers())
        assert response.status_code == 500
        assert response.json()["error_id"] == "migration_required_error"
        assert "MigrationManager" in response.json()["detail"]
        with pytest.raises(MigrationRequiredError):
            client.portal.call(areconcile_service_accounts, app)
    assert not inspect(db.db_engine).has_table("agno_service_account_tokens")
    asyncio.run(MigrationManager(db).up(table_type="service_accounts"))
    with TestClient(server(adapter(db_file=file))[0]) as client:
        issue(client, path)


def test_sync_reconciliation_runs_release_lifespan(tmp_path):
    file = str(tmp_path / "sync-release.db")
    app, _, path = server(SqliteDb(db_file=file))
    with TestClient(app) as client:
        token = issue(client, path)["token"]
    removed, _, _ = server(SqliteDb(db_file=file), declared=False)
    reconcile_service_accounts(removed)
    with TestClient(server(SqliteDb(db_file=file))[0]) as client:
        assert client.post(ROUTE, headers=bearer(token), data=FIELDS).status_code == 401


def test_disabled_auto_provision_does_not_create_token_table(tmp_path):
    from sqlalchemy import inspect

    db = SqliteDb(db_file=str(tmp_path / "disabled.db"))
    app, _, path = server(db, auto_provision=False)
    with TestClient(app) as client:
        response = client.get(path + "/tokens", headers=admin_headers())
        assert response.json()["error_id"] == "migration_required_error"
    assert not inspect(db.db_engine).has_table("agno_service_account_tokens")


async def test_sync_reconciliation_rejects_running_loop(tmp_path):
    app, _, _ = server(SqliteDb(db_file=str(tmp_path / "loop.db")))
    with pytest.raises(RuntimeError, match="await areconcile_service_accounts"):
        reconcile_service_accounts(app)


@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
def test_account_list_excludes_retired_before_pagination(tmp_path, adapter):
    db = adapter(db_file=str(tmp_path / "filter.db"))
    old = ServiceAccount("a-old-worker", Role("sync", SCOPES))
    with TestClient(server(db, extra_accounts=[old])[0]):
        pass

    app, _, path = server(db)
    with TestClient(app) as client:
        client.portal.call(areconcile_service_accounts, app)
        assert client.patch(path, headers=admin_headers(), json={"disabled": True}).status_code == 204
        params = {"include_revoked": False, "limit": 1, "sort_by": "name", "sort_order": "asc"}
        result = client.get("/service-accounts", headers=admin_headers(), params=params).json()
        assert [item["id"] for item in result["data"]] == [path.split("/")[-1]]
        assert result["meta"]["total_count"] == result["meta"]["total_pages"] == 1
        for query in ({}, {"include_revoked": True}):
            rows = client.get("/service-accounts", headers=admin_headers(), params=query).json()["data"]
            assert any(row["id"] == old._id and row["retired_at"] is not None for row in rows)

        # The route falls back to the adapter when named credential storage is unavailable.
        app.state.service_account_verifier._credentials = None
        fallback = client.get("/service-accounts", headers=admin_headers(), params=params).json()
        assert [item["id"] for item in fallback["data"]] == [path.split("/")[-1]]
        assert fallback["meta"] == result["meta"]
