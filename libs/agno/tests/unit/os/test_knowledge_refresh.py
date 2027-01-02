"""Native refresh through the HTTP and workflow boundaries, with offline sources."""

import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.job_queue.store import InMemoryQueueStore
from agno.knowledge import DocsKnowledge, Knowledge, WebsiteKnowledge
from agno.knowledge.page import PageRefreshPreview, PageSyncProgress, SyncReport
from agno.os import AgentOS, QueueConfig
from agno.os.job_queue import QueueWorker, queue_lifespan
from agno.os.service_accounts import ServiceAccountVerifier, generate_token


@pytest.fixture
def db(tmp_path):
    return SqliteDb(db_file=str(tmp_path / "runs.db"))


def collection(name="Docs", cls=DocsKnowledge, db=None, **kwargs):
    kb = cls(
        name=name,
        url="https://docs.example.org",
        db=db or PostgresDb(db_url="postgresql+psycopg://localhost/offline"),
        **kwargs,
    )
    kb.arefresh = AsyncMock(return_value=SyncReport(status="completed", discovered=2, indexed=1, changed=1, updated=2))
    kb._apublished_page_count = AsyncMock(return_value=2)
    kb.aget_valid_filters = AsyncMock(return_value=[])
    return kb


def client(app, token=None):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://local",
        headers={"Authorization": f"Bearer {token}"} if token else {},
    )


async def wait(api, path, stage=None):
    for _ in range(150):
        response = await api.get(path)
        assert response.status_code == 200, response.text
        data = response.json()
        if stage and (data["progress"] or {}).get("stage") == stage:
            return data
        if data["status"] not in ("PENDING", "RUNNING"):
            return data
        await asyncio.sleep(0.025)
    pytest.fail(str(data))


@pytest.mark.asyncio
@pytest.mark.parametrize("partial", [False, True])
async def test_native_refresh(db, partial):
    kb = collection()
    if partial:
        kb.arefresh.return_value = SyncReport(status="partial", failed=2, unknown=1, errors=("incomplete_discovery",))
    ordinary = Knowledge(db=db, vector_db=MagicMock(), name="Other")
    server = AgentOS(db=db, knowledge=[ordinary, kb], telemetry=False)
    app = server.get_app()
    assert not server.workflows
    headers = {"Idempotency-Key": "release"}
    async with client(app) as api:
        for options in ({"url": "http://invalid"}, {"force": "false"}, {"paths": []}, {"max_pages": 5}):
            assert (await api.post("/knowledge/refresh", json=options)).status_code == 422
        for key in (ordinary.id, "missing"):
            assert (await api.post("/knowledge/refresh", params={"knowledge_id": key})).status_code == 404
        kb.arefresh.assert_not_called()
        response = await api.post("/knowledge/refresh", headers=headers)
        assert response.status_code == 202, response.text
        assert response.json()["knowledge_id"] == kb.id
    async with client(app) as api:
        data = await wait(api, "/knowledge/refresh/" + response.json()["run_id"])
        assert data["status"] == ("ERROR" if partial else "COMPLETED"), data
        assert data["report"], data
        assert data["report"]["failed" if partial else "updated"] == 2
        assert (await api.post("/knowledge/refresh", headers=headers)).json() == response.json()
        assert (await api.post("/knowledge/refresh", headers=headers, json={"force": True})).status_code == 409
        kb.arefresh.assert_awaited_once()
        config = await api.get("/knowledge/config", params={"knowledge_id": kb.id})
        assert config.status_code == 200, config.text
        info = config.json()["refresh"]
        status = (await api.get("/knowledge/status")).json()
        assert status == [dict(info, knowledge_id=kb.id, name="Docs", history_available=True, error=None)]
        assert info["last_attempt"]["run_id"] == data["run_id"]
        assert bool(info["last_success"]) != partial
        assert set(info["actions"]) == {"refresh", "force", "reindex", "cancel"}


@pytest.mark.asyncio
async def test_failed_receipt_read_releases_refresh_key(db, monkeypatch):
    from agno.run.cancel import get_cancellation_manager

    kb = collection()
    app = AgentOS(db=db, knowledge=[kb], telemetry=False).get_app()
    headers = {"Idempotency-Key": "release"}
    async with client(app) as api:
        read = MagicMock(side_effect=RuntimeError("read failed"))
        with monkeypatch.context() as failure:
            failure.setattr(db, "get_run", read)
            assert (await api.post("/knowledge/refresh", headers=headers)).status_code == 503
        kb.arefresh.assert_not_called()
        run_id = read.call_args.kwargs["run_id"]
        assert run_id not in get_cancellation_manager().get_active_runs()
        assert db.get_run(run_id) is None

        retry = await api.post("/knowledge/refresh", headers=headers)
        assert retry.status_code == 202
        result = await wait(api, "/knowledge/refresh/" + retry.json()["run_id"])
        assert result["status"] == "COMPLETED"
        kb.arefresh.assert_awaited_once()


def account(db, name, key, scopes=None):
    token, digest, prefix = generate_token()
    db.create_service_account(
        dict(
            id=name,
            name=name,
            token_hash=digest,
            token_prefix=prefix,
            scopes=scopes or [f"knowledge:{key}:refresh"],
            created_at=int(time.time()),
            user_id="owner",
        )
    )
    return token


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["success", "revoked", "changed", "cancel"])
async def test_queued_service_identity(db, monkeypatch, outcome):
    docs = collection()
    site = collection("Website", WebsiteKnowledge)
    key = site.id
    token = account(db, "deploy", key)
    other = account(db, "another", key)
    queue = QueueConfig(durable=True, db=InMemoryQueueStore())
    os = AgentOS(db=db, knowledge=[docs, site], queue=queue, telemetry=False)
    app = os.get_app()
    app.state.service_account_verifier = ServiceAccountVerifier(db=db)
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    async with queue_lifespan(app, os), client(app, token) as api, client(app) as admin:
        choices = await admin.post("/knowledge/refresh")
        assert choices.status_code == 400 and key in choices.text and docs.id in choices.text
        for flag in ["force", "reindex"]:
            assert (await api.post("/knowledge/refresh", json={flag: True})).status_code == 403
        assert (await api.post("/knowledge/refresh", params={"knowledge_id": docs.id})).status_code == 403
        response = await api.post("/knowledge/refresh", headers={"Idempotency-Key": "deploy"})
        assert response.status_code == 202, response.text
        assert response.json()["knowledge_id"] == key
        path = "/knowledge/refresh/" + response.json()["run_id"]
        async with client(app, other) as stranger:
            assert (await stranger.get(path)).status_code == 403
            assert (await stranger.post(path + "/cancel")).status_code == 403
        if outcome == "cancel":
            assert (await api.post(path + "/cancel")).json()["status"] == "CANCELLED"
            site.arefresh.assert_not_awaited()
            return
        if outcome == "changed":
            site.public_url = "https://new.example.org"
        if outcome == "revoked":
            db.update_service_account("deploy", revoked_at=int(time.time()))
        worker = app.state.queue_worker
        job = await worker.store.claim_job(worker.worker_id, queue.lock_grace_seconds)
        assert job["max_attempts"] == 1
        await worker._execute_claimed(job)
        data = await wait(api if outcome == "success" else admin, path)
        assert data["status"] == ("COMPLETED" if outcome == "success" else "ERROR"), data
        assert site.arefresh.await_count == int(outcome == "success")
        docs.arefresh.assert_not_called()


@pytest.mark.asyncio
async def test_live_progress_and_cancellation(db):
    kb = collection()
    stopped = asyncio.Event()

    async def slow(**kwargs):
        kwargs["on_progress"](PageSyncProgress(stage="publishing", discovered=20, processed=7))
        try:
            await asyncio.sleep(30)
        finally:
            stopped.set()

    kb.arefresh.side_effect = slow
    app = AgentOS(db=db, knowledge=[kb], telemetry=False).get_app()
    async with client(app) as api:
        run = await api.post("/knowledge/refresh", json={"reindex": True, "force": True})
        path = "/knowledge/refresh/" + run.json()["run_id"]
        progress = await wait(api, path, "publishing")
        assert progress["progress"]["processed"] == 7
        active = (await api.get("/knowledge/config")).json()["refresh"]["active"]
        assert (await api.get("/knowledge/status")).json()[0]["active"] == active
        assert active[0]["run_id"] == progress["run_id"]
        assert kb.arefresh.await_args.kwargs["reindex"] is True
        validate = kb.arefresh.await_args.kwargs["validate_discovery"]
        validate(1, 10)
        with pytest.raises(ValueError):
            validate(0, 10)
        await api.post(path + "/cancel")
        assert (await wait(api, path))["status"] == "CANCELLED"
        assert stopped.is_set()


@pytest.mark.parametrize("revoked", [False, True])
@pytest.mark.parametrize("collection_id", [None, "docs-prod"])
def test_declared_deployment_credential(db, monkeypatch, revoked, collection_id):
    import jwt
    from fastapi.testclient import TestClient

    from agno.os.authz import Authorization, Role, ServiceAccount

    secret = "local-test-signing-key-for-fixture-only"
    kb = collection("Agno Docs", id=collection_id)
    assert kb.id == (collection_id or "agno-docs")
    site = collection("Agno Docs", WebsiteKnowledge, id="site")
    kb.db = site.db = db
    # Both page catalogs use SQLite in this test.
    kb.asetup = AsyncMock()
    site.asetup = AsyncMock()
    role = Role("deploy", scopes=[f"knowledge:{kb.id}:refresh"])
    account = ServiceAccount("worker", role)
    auth = Authorization(
        roles=[role], service_accounts=[account], verification_keys=[secret], algorithm="HS256", audience="docs"
    )
    queue = QueueConfig(durable=True, db=InMemoryQueueStore())
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    conflicts = [Knowledge(name="Payroll Notes", db=db), Knowledge(name="payroll_notes", db=db)]
    server = AgentOS(
        id="docs", db=db, knowledge=[kb, site, *conflicts], authorization=auth, queue=queue, telemetry=False
    )
    app = server.get_app()

    def signed(scopes):
        claims = {"sub": "admin", "aud": "docs", "scopes": scopes, "exp": int(time.time()) + 300}
        return {"Authorization": "Bearer " + jwt.encode(claims, secret, algorithm="HS256")}

    admin = signed(["agent_os:admin"])
    with TestClient(app) as api:
        path = "/service-accounts/" + account._id + "/tokens"
        issued = api.post(path, headers=admin, json={"name": "deployment"})
        assert issued.status_code == 201, issued.text
        headers = {"Authorization": "Bearer " + issued.json()["token"]}
        url = "/knowledge/refresh"
        blocked = api.post(url, headers=headers, params={"knowledge_id": conflicts[0].id})
        assert blocked.status_code == 409
        assert "payroll" not in blocked.text.lower() and db.knowledge_table_name not in blocked.text
        assert api.post(url, headers=headers, params={"knowledge_id": site.id}).status_code == 403
        assert api.post(url, headers=headers, json={"reindex": True}).status_code == 403
        assert api.post("/knowledge/content", headers=headers).status_code == 403
        assert api.post(url, headers=signed(["knowledge:write"])).status_code == 403
        assert api.post(url, params={"require_read": True}, headers=headers).status_code == 403
        worker = app.state.queue_worker
        assert api.portal.call(worker.store.claim_job, worker.worker_id, queue.lock_grace_seconds) is None
        params = {"knowledge_id": kb.id} if collection_id else {}
        receipt = api.post(url, headers=headers, params=params)
        assert receipt.status_code == 202, receipt.text
        assert receipt.json()["knowledge_id"] == kb.id
        poll = url + "/" + receipt.json()["run_id"]
        assert api.get(poll, headers=headers).status_code == 200
        if revoked:
            api.portal.call(auth.aset_role_scopes, "deploy", [])
            assert api.post(poll + "/cancel", headers=headers).status_code == 403
        worker = app.state.queue_worker
        job = api.portal.call(worker.store.claim_job, worker.worker_id, queue.lock_grace_seconds)
        api.portal.call(worker._execute_claimed, job)
        data = api.get(poll, headers=admin).json()
        assert data["status"] == ("ERROR" if revoked else "COMPLETED"), data
        assert kb.arefresh.await_count == int(not revoked)
        site.arefresh.assert_not_called()


@pytest.mark.asyncio
async def test_flag_resolution_and_combined_permissions(db):
    docs, site = collection(id="docs"), collection("Site", WebsiteKnowledge)
    docs_id, site_id = docs.id, site.id
    token = account(
        db,
        "operator",
        docs_id,
        scopes=["knowledge:refresh", f"knowledge:{site_id}:force", f"knowledge:{docs_id}:reindex", "config:read"],
    )
    app = AgentOS(db=db, knowledge=[docs, site], telemetry=False).get_app()
    app.state.service_account_verifier = ServiceAccountVerifier(db=db)
    async with client(app, token) as api:
        url = "/knowledge/refresh"
        config = await api.get("/config")
        entries = config.json()["knowledge"]["knowledge_instances"]
        assert {c["id"]: c["refresh_actions"] for c in entries} == {
            docs_id: ["refresh", "reindex", "cancel"],
            site_id: ["refresh", "force", "cancel"],
        }
        assert (await api.post(url, json={"force": True, "reindex": True})).status_code == 403
        result = await api.post(url, json={"force": True})
        assert result.status_code == 202, result.text
        assert result.json()["knowledge_id"] == site_id
        assert (await wait(api, url + "/" + result.json()["run_id"]))["status"] == "COMPLETED"
        docs.arefresh.assert_not_called()


@pytest.mark.asyncio
async def test_independent_catalogs_preserve_existing_config_without_run_database(db, tmp_path):
    docs, site = collection(), collection("Site", WebsiteKnowledge)
    docs.db = db
    site.db = SqliteDb(db_file=str(tmp_path / "other.db"), id="other")
    app = AgentOS(knowledge=[docs, site], telemetry=False).get_app()
    async with client(app) as api:
        params = {"knowledge_id": docs.id}
        config = await api.get("/knowledge/config", params=params)
        assert config.status_code == 200, config.text
        assert config.json().get("refresh") is None
        status = (await api.get("/knowledge/status")).json()
        assert len(status) == 2 and all(not entry["history_available"] and not entry["actions"] for entry in status)
        instances = (await api.get("/config")).json()["knowledge"]["knowledge_instances"]
        assert len(instances) == 2 and all(not kb["refresh_actions"] for kb in instances)
        response = await api.post("/knowledge/refresh", params=params)
        assert response.status_code == 503 and "AgentOS(db=" in response.text
        docs.arefresh.assert_not_called()


def test_overlapping_refreshes_after_app_creation_on_another_loop(db):
    kb = collection(id="docs")
    kb.db = db

    async def build():
        return AgentOS(db=db, knowledge=[kb], telemetry=False).get_app()

    app = asyncio.run(build())

    async def submit():
        async with client(app) as api:
            url = "/knowledge/refresh"
            headers = {"Idempotency-Key": "release"}
            first, retry = await asyncio.gather(api.post(url, headers=headers), api.post(url, headers=headers))
            assert first.status_code == retry.status_code == 202
            assert first.json() == retry.json()
            assert (await wait(api, url + "/" + first.json()["run_id"]))["status"] == "COMPLETED"

    asyncio.run(submit())
    kb.arefresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_queued_refresh_is_immutable_and_cancellation_is_final(db, monkeypatch):
    kb = collection()
    server = AgentOS(db=db, knowledge=[kb], queue=QueueConfig(durable=True, db=InMemoryQueueStore()), telemetry=False)
    app = server.get_app()
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    headers = {"Idempotency-Key": "release"}
    async with queue_lifespan(app, server), client(app) as api:
        receipt = await api.post("/knowledge/refresh", headers=headers)
        run_id = receipt.json()["run_id"]
        store = app.state.queue_worker.store
        ticket = await store.get_job(run_id)
        original = ticket["payload"]["input"]
        edit = await api.post(
            f"/workflows/{ticket['component_id']}/runs/{run_id}/edit",
            data={"message": json.dumps({**original, "options": {"reason": "edited"}})},
        )
        assert edit.status_code == 409
        assert (await store.get_job(run_id))["payload"]["input"] == original
        assert (await api.post(f"/knowledge/refresh/{run_id}/cancel")).json()["status"] == "CANCELLED"
        assert (await api.post("/knowledge/refresh", headers=headers)).json() == receipt.json()
        assert await store.claim_job("worker", 60) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("aborted", [False, True])
async def test_duplicate_durable_receipt_is_immediately_pollable_on_another_replica(db, monkeypatch, aborted):
    from agno.os import job_queue

    kb = collection()
    queue = QueueConfig(durable=True, db=InMemoryQueueStore())
    a = AgentOS(db=db, knowledge=[kb], queue=queue, telemetry=False)
    b = AgentOS(db=db, knowledge=[kb], queue=queue, telemetry=False)
    first, second = a.get_app(), b.get_app()
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    entered = asyncio.Event()
    prepare = job_queue.aprepare_accepted_or_abort

    async def delayed(*args, **kwargs):
        entered.set()
        await asyncio.sleep(0.2)
        await prepare(*args, **kwargs)

    headers = {"Idempotency-Key": "deploy-1"}
    async with queue_lifespan(first, a), queue_lifespan(second, b), client(first) as one, client(second) as two:
        if aborted:
            with monkeypatch.context() as failure:
                failure.setattr(job_queue, "aprepare_queued_run", AsyncMock(side_effect=RuntimeError("storage down")))
                assert (await one.post("/knowledge/refresh", headers=headers)).status_code == 500
        monkeypatch.setattr(job_queue, "aprepare_accepted_or_abort", delayed)
        pending = asyncio.create_task(one.post("/knowledge/refresh", headers=headers))
        await asyncio.wait_for(entered.wait(), timeout=3)
        retry = await two.post("/knowledge/refresh", headers=headers)
        assert retry.status_code == 202, retry.text
        poll = await two.get("/knowledge/refresh/" + retry.json()["run_id"])
        assert (await pending).json() == retry.json()
        assert poll.status_code == 200, poll.text
        worker = first.state.queue_worker
        job = await worker.store.claim_job(worker.worker_id, 60)
        assert job["id"] == retry.json()["run_id"]
        assert await worker.store.claim_job(worker.worker_id, 60) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("collection_id, new_name", [(None, "AGNO_Docs"), ("manual", "New name")])
async def test_same_id_retains_history_and_retry_across_rename(db, collection_id, new_name):
    before = collection("Agno Docs", id=collection_id)
    headers = {"Idempotency-Key": "publish-manual"}
    async with client(AgentOS(db=db, knowledge=[before], telemetry=False).get_app()) as api:
        receipt = await api.post("/knowledge/refresh", headers=headers)
        run_id = receipt.json()["run_id"]
        assert (await wait(api, "/knowledge/refresh/" + run_id))["status"] == "COMPLETED"

    after = collection(new_name, id=collection_id)
    assert before.id == after.id
    async with client(AgentOS(db=db, knowledge=[after], telemetry=False).get_app()) as api:
        history = (await api.get("/knowledge/config", params={"knowledge_id": after.id})).json()["refresh"]
        assert history["last_success"]["run_id"] == run_id
        retry = await api.post("/knowledge/refresh", headers=headers, params={"knowledge_id": after.id})
        assert retry.json() == receipt.json()
        after.arefresh.assert_not_called()


@pytest.mark.asyncio
async def test_config_does_not_attribute_an_old_success_to_a_replaced_site(db):
    kb = collection()
    app = AgentOS(db=db, knowledge=[kb], telemetry=False).get_app()
    async with client(app) as api:
        receipt = await api.post("/knowledge/refresh")
        path = "/knowledge/refresh/" + receipt.json()["run_id"]
        assert (await wait(api, path))["status"] == "COMPLETED"
        kb.public_url = "https://other.example.org"
        history = (await api.get("/knowledge/config")).json()["refresh"]
        assert history["last_success"] is None and history["last_attempt"] is None
        assert (await api.get(path)).status_code == 200


@pytest.mark.asyncio
async def test_cancelling_another_users_refresh_requires_read_and_refresh(db, monkeypatch):
    kb = collection()
    key = kb.id
    reader = account(db, "reviewer", key, scopes=["knowledge:read"])
    other = account(db, "other", key, scopes=[f"knowledge:{key}:read", "knowledge:other:refresh"])
    operator = account(db, "operator", key, scopes=[f"knowledge:{key}:read", f"knowledge:{key}:refresh"])
    server = AgentOS(db=db, knowledge=[kb], queue=QueueConfig(durable=True, db=InMemoryQueueStore()), telemetry=False)
    app = server.get_app()
    app.state.service_account_verifier = ServiceAccountVerifier(db=db)
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    async with queue_lifespan(app, server), client(app, reader) as reviewer, client(app) as admin:
        assert (await reviewer.post("/knowledge/refresh")).status_code == 403
        receipt = await admin.post("/knowledge/refresh")
        path = "/knowledge/refresh/" + receipt.json()["run_id"]
        config = await reviewer.get("/knowledge/config")
        assert config.json()["refresh"]["actions"] == []
        assert (await reviewer.get(path)).status_code == 200
        assert (await reviewer.post(path + "/cancel")).status_code == 403
        async with client(app, other) as api:
            assert (await api.get(path)).status_code == 200
            assert (await api.post(path + "/cancel")).status_code == 403
        async with client(app, operator) as api:
            assert (await api.get(path)).json()["status"] == "PENDING"
            assert (await api.post(path + "/cancel")).json()["status"] == "CANCELLED"
        kb.arefresh.assert_not_called()


@pytest.mark.asyncio
async def test_in_memory_run_store_poll_history_and_retry():
    from agno.db.in_memory import InMemoryDb

    kb = collection()
    app = AgentOS(db=InMemoryDb(), knowledge=[kb], telemetry=False).get_app()
    async with client(app) as api:
        headers = {"Idempotency-Key": "publish-docs"}
        receipt = await api.post("/knowledge/refresh", headers=headers)
        assert receipt.status_code == 202, receipt.text
        run = await wait(api, "/knowledge/refresh/" + receipt.json()["run_id"])
        assert run["status"] == "COMPLETED"
        assert (await api.post("/knowledge/refresh", headers=headers)).json() == receipt.json()
        history = (await api.get("/knowledge/config")).json()["refresh"]
        assert history["last_success"]["run_id"] == run["run_id"]
        kb.arefresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_retry_after_adding_another_eligible_collection(db):
    docs = collection()
    site = collection("Site", WebsiteKnowledge)
    app = AgentOS(db=db, knowledge=[docs], telemetry=False).get_app()
    headers = {"Idempotency-Key": "deploy-1"}
    async with client(app) as api:
        original = await api.post("/knowledge/refresh", headers=headers)
        assert original.status_code == 202
        await wait(api, "/knowledge/refresh/" + original.json()["run_id"])
    updated = AgentOS(db=db, knowledge=[docs, site], telemetry=False).get_app()
    async with client(updated) as api:
        assert (await api.post("/knowledge/refresh")).status_code == 400
        retry = await api.post("/knowledge/refresh", headers=headers)
        assert retry.status_code == 202 and retry.json() == original.json()
        different = await api.post("/knowledge/refresh", headers=headers, params={"knowledge_id": site.id})
        assert different.status_code == 409
        docs.public_url = "https://replacement.example.org"
        assert (await api.post("/knowledge/refresh", headers=headers)).status_code == 409
        docs.arefresh.assert_awaited_once()
        site.arefresh.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["database", "same_db_id", "catalog", "files", "vectors", "index_version"])
@pytest.mark.parametrize("collection_id", [None, "manual"])
async def test_same_id_cannot_redirect_queued_work(db, monkeypatch, change, collection_id):
    original = collection(id=collection_id)
    queue = QueueConfig(durable=True, db=InMemoryQueueStore())
    server = AgentOS(db=db, knowledge=[original], queue=queue, telemetry=False)
    app = server.get_app()
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    headers = {"Idempotency-Key": "publish"}
    async with queue_lifespan(app, server), client(app) as api:
        receipt = await api.post("/knowledge/refresh", headers=headers)
        assert receipt.status_code == 202
        options = {
            "database": {"db": PostgresDb(db_url="postgresql+psycopg://localhost/other")},
            "same_db_id": {"db": PostgresDb(db_url="postgresql+psycopg://localhost/other", id=original.db.id)},
            "index_version": {"index_version": "updated"},
            "catalog": {"db": PostgresDb(db_engine=original.db.db_engine, id=original.db.id, knowledge_table="other")},
            "files": {"files_table": "other_files"},
            "vectors": {"vectors_table": "other_vectors"},
        }
        replacement = collection(id=collection_id, **options[change])
        server.knowledge = [replacement]
        server.resync(app)
        worker = app.state.queue_worker
        job = await worker.store.claim_job(worker.worker_id, 60)
        await worker._execute_claimed(job)
        replacement.arefresh.assert_not_called()
        result = await wait(api, "/knowledge/refresh/" + receipt.json()["run_id"])
        assert result["status"] == "ERROR"
        assert (await api.post("/knowledge/refresh", headers=headers)).status_code == 409
        assert (await api.get("/knowledge/config")).json()["refresh"]["last_attempt"] is None


@pytest.mark.asyncio
async def test_status_and_preview_are_scoped_and_never_submit(db, monkeypatch):
    docs, site = collection(), collection("Site", WebsiteKnowledge)
    docs.public_url = "https://public.example.org/docs"
    docs._apublished_page_count.return_value = 0
    docs.apreview_refresh = AsyncMock(
        return_value=PageRefreshPreview(
            published=0,
            discovered=4122,
            new=4122,
            needs_inspection=0,
            potentially_removed=0,
            complete=True,
            issue_count=0,
            reindex=False,
            force=False,
            shrink_blocked=False,
        )
    )
    site.apreview_refresh = AsyncMock()
    key, second = docs.id, site.id
    reader = account(db, "reader", key, [f"knowledge:{key}:read"])
    deploy = account(db, "deploy", key)
    queue = QueueConfig(durable=True, db=InMemoryQueueStore())
    os = AgentOS(db=db, knowledge=[docs, site], queue=queue, telemetry=False)
    app = os.get_app()
    app.state.service_account_verifier = ServiceAccountVerifier(db=db)
    monkeypatch.setattr(QueueWorker, "start", AsyncMock())
    path = "/knowledge/refresh/preview"
    status = "/knowledge/status"
    params = {"knowledge_id": key}
    async with queue_lifespan(app, os), client(app, reader) as api:
        visible = (await api.get(status)).json()
        assert len(visible) == 1 and visible[0]["knowledge_id"] == key
        assert visible[0]["page_count"] == 0 and not visible[0]["actions"]
        assert visible[0]["source"] == docs.public_url and docs.index_url not in str(visible)
        assert visible[0]["last_attempt"] is None and not visible[0]["active"]
        assert (await api.get(status, params={"knowledge_id": second})).status_code == 403
        assert (await api.post(path, params=params)).status_code == 403
        site._apublished_page_count.assert_not_called()
        async with client(app, deploy) as operator:
            assert (await operator.get(status, params=params)).status_code == 403
            assert (await operator.post(path, params={"knowledge_id": second})).status_code == 403
            for flag in ("force", "reindex"):
                assert (await operator.post(path, json={flag: True})).status_code == 403
            for extra in ({"url": "https://bad.invalid"}, {"reindex": "false"}):
                assert (await operator.post(path, json=extra)).status_code == 422
            assert (await operator.post(path + "?url=invalid")).status_code == 422
            assert (await operator.post(path + "?knowledge_id=x&knowledge_id=y")).status_code == 422
            response = await operator.post(path)
            assert response.status_code == 200, response.text
            assert response.json()["new"] == 4122 and response.json()["knowledge_id"] == key
            assert response.json()["source"] == docs.public_url and docs.url not in response.text
            docs.apreview_refresh.assert_awaited_once_with(force=False, reindex=False)
        async with client(app) as admin:
            assert (await admin.post(path)).status_code == 400
            assert (await admin.get(status, params={"knowledge_id": "missing"})).status_code == 404
            assert len((await admin.get(status)).json()) == 2
            docs.apreview_refresh.side_effect = RuntimeError("private.example.org?token=secret")
            error = await admin.post(path, params=params, json={"force": True, "reindex": True})
            assert error.status_code == 503 and "secret" not in error.text
            docs.apreview_refresh.assert_awaited_with(force=True, reindex=True)
        assert not (await api.get(status)).json()[0]["last_attempt"]
        worker = app.state.queue_worker
        assert await worker.store.claim_job(worker.worker_id, queue.lock_grace_seconds) is None
        site.apreview_refresh.assert_not_called()
        docs.arefresh.assert_not_called()
        site.arefresh.assert_not_called()


@pytest.mark.asyncio
async def test_local_refresh_source_preserves_config_and_hides_fetch_origin(db):
    docs = DocsKnowledge(
        name="Local",
        url="http://host.docker.internal:8000/docs",
        db=PostgresDb(db_url="postgresql+psycopg://localhost/offline"),
    )
    docs._apublished_page_count = AsyncMock(return_value=0)
    docs.aget_valid_filters = AsyncMock(return_value=[])
    docs.apreview_refresh = AsyncMock(
        return_value=PageRefreshPreview(
            published=0,
            discovered=1,
            new=1,
            needs_inspection=0,
            potentially_removed=0,
            complete=True,
            issue_count=0,
            reindex=False,
            force=False,
            shrink_blocked=False,
        )
    )
    async with client(AgentOS(db=db, knowledge=[docs], telemetry=False).get_app()) as api:
        config = (await api.get("/knowledge/config")).json()
        assert config["refresh"]["source"] == docs.public_url
        status = await api.get("/knowledge/status")
        preview = await api.post("/knowledge/refresh/preview")
        assert status.json()[0]["source"] == preview.json()["source"] == ""
        assert docs.url not in status.text + preview.text


@pytest.mark.asyncio
@pytest.mark.parametrize("failure,code", [(ValueError, 409), (RuntimeError, 503), (TimeoutError, 503)])
async def test_preview_errors_log_only_collection_and_type(db, monkeypatch, failure, code):
    docs = collection()
    docs.apreview_refresh = AsyncMock(side_effect=failure("private.example.org?token=secret"))
    warnings = []
    monkeypatch.setattr("agno.os.routers.knowledge.refresh.log_warning", warnings.append)
    async with client(AgentOS(db=db, knowledge=[docs], telemetry=False).get_app()) as api:
        response = await api.post("/knowledge/refresh/preview")
        assert response.status_code == code
        assert docs.id in warnings[0] and failure.__name__ in warnings[0]
        assert "secret" not in response.text + str(warnings)
        docs.arefresh.assert_not_called()


@pytest.mark.asyncio
async def test_status_without_managed_collections(db):
    app = AgentOS(db=db, telemetry=False).get_app()
    async with client(app) as api:
        assert (await api.get("/knowledge/status")).json() == []
        assert (await api.post("/knowledge/refresh/preview")).status_code == 404


@pytest.mark.asyncio
async def test_verify_checks_read_on_the_resolved_target_before_submission(db):
    docs, site = collection(), collection("Site", WebsiteKnowledge)
    docs_id, site_id = docs.id, site.id
    token = account(
        db, "operator", docs_id, ["knowledge:refresh", f"knowledge:{docs_id}:read", f"knowledge:{site_id}:reindex"]
    )
    app = AgentOS(db=db, knowledge=[docs, site], telemetry=False).get_app()
    app.state.service_account_verifier = ServiceAccountVerifier(db=db)
    async with client(app, token) as api:
        path = "/knowledge/refresh?require_read=true"
        assert (await api.post(path)).status_code == 400
        assert (await api.post(path, json={"reindex": True})).status_code == 403
        assert (await api.post(path + "&require_read=false")).status_code == 422
        assert (await api.post("/knowledge/refresh?dry_run=true")).status_code == 422
        assert (await api.post("/knowledge/refresh/preview?require_read=true")).status_code == 422
        docs.arefresh.assert_not_called()
        site.arefresh.assert_not_called()
        result = await api.post(path + "&knowledge_id=" + docs_id)
        assert result.status_code == 202
        assert (await wait(api, "/knowledge/refresh/" + result.json()["run_id"]))["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_status_isolates_unavailable_collection(db):
    docs, site = collection(), collection("Site", WebsiteKnowledge)
    site._apublished_page_count.side_effect = RuntimeError("private connection string")
    app = AgentOS(db=db, knowledge=[site, docs], telemetry=False).get_app()
    async with client(app) as api:
        response = await api.get("/knowledge/status")
        assert response.status_code == 200 and "private" not in response.text
        items = {item["name"]: item for item in response.json()}
        assert items["Docs"]["page_count"] == 2
        assert items["Site"]["page_count"] is None
        assert items["Site"]["error"]
        assert docs.arefresh.await_count == site.arefresh.await_count == 0
        db.get_runs = MagicMock(side_effect=RuntimeError("private connection string"))
        response = await api.get("/knowledge/status", params={"knowledge_id": docs.id})
        assert response.status_code == 200 and "private" not in response.text
        info = response.json()[0]
        assert info["page_count"] == 2 and not info["history_available"] and info["error"]


@pytest.mark.asyncio
async def test_index_change_invalidates_success_and_idempotency_key(db):
    before = collection(index_version="1")
    headers = {"Idempotency-Key": "release"}
    async with client(AgentOS(db=db, knowledge=[before], telemetry=False).get_app()) as api:
        receipt = await api.post("/knowledge/refresh", headers=headers)
        assert (await wait(api, "/knowledge/refresh/" + receipt.json()["run_id"]))["status"] == "COMPLETED"

    after = collection(index_version="2")
    async with client(AgentOS(db=db, knowledge=[after], telemetry=False).get_app()) as api:
        assert (await api.get("/knowledge/config")).json()["refresh"]["last_success"] is None
        assert (await api.post("/knowledge/refresh", headers=headers)).status_code == 409
        next_run = await api.post("/knowledge/refresh", headers={"Idempotency-Key": "updated-release"})
        assert (await wait(api, "/knowledge/refresh/" + next_run.json()["run_id"]))["status"] == "COMPLETED"
        after.arefresh.assert_awaited_once()
