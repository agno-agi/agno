"""External credentials and internal work share a declared identity and its live role."""

import time
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS
from agno.os.authz import Authorization, Role, ServiceAccount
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


ADMIN = signed(["agent_os:admin"])


def sync_docs(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Done")


def server(db, *, declared=True, scheduler=False, role_id="sync"):
    role = Role(role_id, SCOPES)
    account = ServiceAccount("docs-sync-worker", role)
    auth = Authorization(
        roles=[role],
        service_accounts=[account] if declared else [],
        scheduler_service_account=account if scheduler else None,
        verification_keys=[KEY],
        algorithm="HS256",
        audit=True,
    )
    workflow = Workflow(id="sync-docs", name="Sync docs", steps=[Step(name="sync", executor=sync_docs)], db=db)
    os = AgentOS(id="docs", db=db, authorization=auth, workflows=[workflow], user_isolation=True, telemetry=False)
    return os.get_app(), auth, "/service-accounts/" + account._id


def issue(client, path, name="github-actions"):
    response = client.post(path + "/tokens", json={"name": name}, headers=ADMIN)
    assert response.status_code == 201, response.text
    assert "no-store" in response.headers["cache-control"]
    return response.json()


@pytest.mark.parametrize("adapter", [SqliteDb, AsyncSqliteDb])
def test_declared_credentials(tmp_path, adapter, caplog):
    def replica():
        return server(adapter(db_file=str(tmp_path / "credentials.db")))

    app, auth, path = replica()
    with TestClient(app) as client:
        assert client.get(path, headers=ADMIN).json()["role"] == "sync"
        assert client.get(path + "/tokens", headers=ADMIN).json()["data"] == []
        for headers in [{}, signed(["service_accounts:write"])]:
            assert client.post(path + "/tokens", headers=headers, json={"name": "ci"}).status_code in (401, 403)
        for fields in ({"scopes": ["agent_os:admin"]}, {"role": "other"}, {"expires_in_days": 0}):
            assert client.post(path + "/tokens", headers=ADMIN, json={"name": "ci", **fields}).status_code == 422
        first = issue(client, path)
        second = issue(client, path, "other")
        headers = bearer(first["token"])
        assert client.post(path + "/tokens", headers=headers, json={"name": "ci"}).status_code == 403
        assert client.post(path + "/tokens", headers=ADMIN, json={"name": first["name"]}).status_code == 409
        response = client.post(ROUTE, data=FIELDS, headers=headers)
        assert response.status_code == 200, response.text
        run = response.json()
        assert run["user_id"] == "sa:docs-sync-worker"
        poll = ROUTE + "/" + run["run_id"]
        params = {"session_id": run["session_id"]}
        assert client.get(poll, params=params, headers=bearer(second["token"])).status_code == 200
        token_path = path + "/tokens/" + first["id"]
        assert client.delete("/service-accounts/unknown/tokens/" + first["id"], headers=ADMIN).status_code == 404
        replacement = client.post(token_path + "/rotate", json={"expires_in_days": 1}, headers=ADMIN)
        assert replacement.status_code == 201, replacement.text
        rotated = replacement.json()
        assert rotated["rotated_from_id"] == first["id"]
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
        assert client.post(token_path + "/rotate", json={}, headers=ADMIN).status_code == 409
        headers = bearer(rotated["token"])
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
        assert client.delete(path + "/tokens/" + second["id"], headers=ADMIN).status_code == 204
        assert client.post(ROUTE, data=FIELDS, headers=bearer(second["token"])).status_code == 401
        assert client.get(path, headers=ADMIN).json()["revoked_at"] is None
        listing = client.get(path + "/tokens", headers=ADMIN)
        assert len(listing.json()["data"]) == 3 and "token_hash" not in listing.text
        assert any(item["last_used_at"] for item in listing.json()["data"])
        audit = client.get("/authz/audit", headers=ADMIN)
        assert audit.status_code == 200, audit.text
        for action in ("token_created", "token_rotated", "token_revoked"):
            assert action in audit.text
        for item in (first, second, rotated):
            assert item["token"] not in listing.text + audit.text + caplog.text
        for disabled, code in ((True, 401), (False, 200)):
            assert client.patch(path, json={"disabled": disabled}, headers=ADMIN).status_code == 204
            assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == code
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
            assert client.post(path + "/tokens", headers=ADMIN, json={"name": "bad"}).status_code == 403
        client.portal.call(auth.aset_role_scopes, "sync", SCOPES)
        assert client.delete(path, headers=ADMIN).status_code == 204
        assert all(item["status"] == "revoked" for item in client.get(path + "/tokens", headers=ADMIN).json()["data"])
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401


@pytest.mark.parametrize("scheduler", [True, False])
def test_retire_or_reserve_identity(tmp_path, scheduler):
    db = SqliteDb(db_file=str(tmp_path / "account.db"))
    app, _, path = server(db)
    with TestClient(app) as client:
        token = issue(client, path)
        headers = bearer(token["token"])
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 200
        new, _, _ = server(db, declared=scheduler, scheduler=scheduler)
        with TestClient(new) as updated:
            assert updated.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
            assert updated.post(path + "/tokens", headers=ADMIN, json={"name": "another"}).status_code in (403, 404)
            assert updated.post("/service-accounts/reconcile", headers=ADMIN).status_code == 204
            assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
    restored, _, _ = server(db)
    with TestClient(restored) as client:
        assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401


def test_migrate_legacy_and_expire_one_credential(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from sqlalchemy import inspect, select

    from agno.db.schemas.service_accounts import ServiceAccount as Record
    from agno.os.service_accounts import generate_token

    db = SqliteDb(db_file=str(tmp_path / "upgrade.db"))
    secret, digest, prefix = generate_token()
    legacy = Record(id=str(uuid4()), name="legacy", token_hash=digest, token_prefix=prefix, scopes=SCOPES)
    db.create_service_account(legacy.to_dict())
    assert "role_id" not in {c["name"] for c in inspect(db.db_engine).get_columns(db.service_accounts_table_name)}
    app, auth, path = server(db)
    with TestClient(app) as client:
        assert client.post(ROUTE, data=FIELDS, headers=bearer(secret)).status_code == 200
        assert (
            client.post("/service-accounts/" + legacy.id + "/tokens", headers=ADMIN, json={"name": "ci"}).status_code
            == 404
        )
        expired = issue(client, path)
        table = app.state.service_account_verifier._credentials.tokens
        with db.db_engine.begin() as conn:
            row = conn.execute(select(table)).mappings().one()
            assert expired["token"] not in str(row)
            conn.execute(table.update().values(expires_at=int(time.time()) - 1))
        assert client.post(ROUTE, data=FIELDS, headers=bearer(expired["token"])).status_code == 401
        assert client.get(path + "/tokens", headers=ADMIN).json()["data"][0]["status"] == "expired"
        current = issue(client, path, "rotate")

        def rotate(_):
            return client.post(path + "/tokens/" + current["id"] + "/rotate", headers=ADMIN, json={})

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(rotate, range(2)))
        assert sorted(r.status_code for r in responses) == [201, 409]
        active = next(r.json() for r in responses if r.status_code == 201)
        assert client.delete(path + "/tokens/" + active["id"], headers=ADMIN).status_code == 204
        worker = auth.service_accounts["docs-sync-worker"]
        client.portal.call(worker._require_dispatch, db, auth.provider, ["workflows:run"], "workflows", "sync-docs")
        assert client.post(ROUTE, data=FIELDS, headers=bearer(secret)).status_code == 200


def test_role_reassignment_and_socket_revocation(tmp_path):
    from unittest.mock import patch

    from agno.run.authorization import current_authorization

    db = SqliteDb(db_file=str(tmp_path / "deploy.db"))
    old, _, path = server(db)
    with TestClient(old) as first:
        issued = issue(first, path)
        headers = bearer(issued["token"])
        changed, _, _ = server(db, role_id="new-sync")
        with TestClient(changed) as client:
            assert client.post(ROUTE, data=FIELDS, headers=headers).status_code == 401
            assert client.post("/service-accounts/reconcile", headers=ADMIN).status_code == 204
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
                assert client.delete(path + "/tokens/" + issued["id"], headers=ADMIN).status_code == 204
                ws.send_json(action)
                assert ws.receive_json()["error"] == "Insufficient permissions to run this workflow"
