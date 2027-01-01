"""Task approval and eval suite jobs share one PostgreSQL queue."""

import pytest
from httpx import ASGITransport, AsyncClient

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.eval import Case, EvalSuite
from agno.job_queue import QueueConfig
from agno.os import AgentOS, OSManager
from agno.os.job_queue import QueueWorker, resolve_queue_store
from agno.workflow import Step, Workflow
from tests.integration.db.test_company_execution_parity import accepted, execute
from tests.unit.eval.test_suite import StubScorer
from tests.unit.os.test_company_one_filesystem import postgres_url as postgres_url
from tests.unit.os.test_company_task_approval import publish_release
from tests.unit.os.test_mini_agent_tasks import ScriptedModel


@pytest.mark.asyncio
@pytest.mark.parametrize("executor", ["agent", "workflow"])
async def test_paused_task_and_eval_suite_share_queue(executor, postgres_url):
    db = PostgresDb(db_url=postgres_url)
    context_lookups = []

    def current_context():
        context_lookups.append(1)
        return "Task context"

    writer = Agent(
        id="writer",
        db=db,
        model=ScriptedModel([("publish_release", {})]),
        tools=[publish_release],
        context=current_context,
        telemetry=False,
    )
    workflow = Workflow(id="draft", db=db, steps=[Step(name="publish", agent=writer)], telemetry=False)
    reader = Agent(id="reader", db=db, model=ScriptedModel(), telemetry=False)
    suite = EvalSuite(id="quality", cases=(Case(name="read", agent=reader, input="Read", scorers=[StubScorer()]),))
    config = QueueConfig(durable=True, db=db)
    server = AgentOS(
        db=db,
        agents=[writer, reader],
        workflows=[workflow],
        queue=config,
        evals=[suite],
        manager=OSManager(model=ScriptedModel(), access_docs=False),
        api_docs_enabled=False,
        telemetry=False,
    )
    app = server.get_app()
    components = {"writer": writer, "reader": reader, "draft": workflow}
    worker = QueueWorker(
        resolve_queue_store(config, db), lambda kind, id, scope=None: components.get(id), config, authorization_app=app
    )
    worker._company_db = db
    worker._resolve_eval_suite_handles = lambda: (server.dbs, server._agents, server._teams, server._eval_suites)
    app.state.queue_worker = worker
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            task = await accepted(client, executor, "writer" if executor == "agent" else "draft")
            path = f"/company/tasks/{task['id']}"
            start = await client.post(path + "/runs")
            assert start.status_code == 202, start.text
            parked = await execute(worker)
            assert parked["status"] == "paused"
            assert context_lookups == [1]
            (approval,) = (await client.get(path)).json()["pending_approvals"]

            # An eval can run or be cancelled without disturbing the paused ticket.
            route = "/eval-suites/quality/runs?background=true"
            submitted = await client.post(route, json={})
            assert submitted.status_code == 202, submitted.text
            finished = await execute(worker)
            assert finished["id"] == submitted.json()["id"] and finished["status"] == "completed"
            assert (await client.get("/eval-runs?status=PASS")).json()["meta"]["total_count"] == 1
            cancel_id = (await client.post(route, json={})).json()["id"]
            assert (await client.post(f"/eval-runs/{cancel_id}/cancel")).status_code == 200
            cancelled = (await client.get("/eval-runs?status=CANCELLED")).json()["data"]
            assert [run["id"] for run in cancelled] == [cancel_id]
            assert (await worker.store.get_job(parked["id"]))["status"] == "paused"
            assert context_lookups == [1]

            decision = await client.post(f"/approvals/{approval['id']}/resolve", json={"status": "approved"})
            assert decision.status_code == 200, decision.text
            resumed = await execute(worker)
            assert resumed["id"] == parked["id"] and resumed["status"] == "completed"
            done = (await client.get(path)).json()
            assert done["status"] == "in_review" and done["pending_approvals"] == []
            assert done["result"]["content"] == "published"
            # Continuing the paused run refreshes its context once after approval.
            assert context_lookups == [1, 1]
            assert (await client.get("/eval-runs?status=PASS")).json()["meta"]["total_count"] == 1
            assert [run["id"] for run in (await client.get("/eval-runs?status=CANCELLED")).json()["data"]] == [
                cancel_id
            ]
    finally:
        db.close()


@pytest.mark.asyncio
async def test_declared_eval_credential_is_checked_again_at_dispatch(postgres_url):
    from agno.os.authz import Authorization, Role, ServiceAccount
    from tests.integration.os.test_declared_credentials import KEY, admin_headers, bearer

    db = PostgresDb(db_url=postgres_url)
    grants = ["evals:write", "agents:reader:run", "schedules:write"]
    role = Role("evaluator", grants)
    account = ServiceAccount("quality-worker", role)
    auth = Authorization(roles=[role], service_accounts=[account], verification_keys=[KEY], algorithm="HS256")
    reader = Agent(id="reader", db=db, model=ScriptedModel(), telemetry=False)
    suite = EvalSuite(id="quality", cases=(Case(name="read", agent=reader, input="Read", scorers=[StubScorer()]),))
    server = AgentOS(
        id="docs",
        db=db,
        agents=[reader],
        evals=[suite],
        authorization=auth,
        scheduler=True,
        scheduler_base_url="http://test",
        telemetry=False,
    )
    app = server.get_app()
    config = QueueConfig(durable=True, db=db)
    worker = QueueWorker(resolve_queue_store(config, db), lambda *args: reader, config, authorization_app=app)
    worker._resolve_eval_suite_handles = lambda: (server.dbs, server._agents, server._teams, server._eval_suites)
    route = "/eval-suites/quality/runs"
    try:
        async with (
            app.router.lifespan_context(app),
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
        ):
            app.state.queue_worker = worker
            path = f"/service-accounts/{account._id}/tokens"
            issued = await client.post(path, headers=admin_headers(), json={"name": "ci"})
            assert issued.status_code == 201, issued.text
            headers = bearer(issued.json()["token"])
            schedule = await client.post(
                "/schedules", headers=headers, json={"name": "quality", "endpoint": route, "payload": {}}
            )
            assert schedule.status_code == 201, schedule.text
            for change in ("none", "target", "evals", "revoke"):
                submitted = await client.post(route + "?background=true", headers=headers, json={})
                assert submitted.status_code == 202, submitted.text
                if change == "target":
                    await auth.aset_role_scopes(role.id, ["evals:write"])
                elif change == "evals":
                    await auth.aset_role_scopes(role.id, ["agents:reader:run"])
                elif change == "revoke":
                    revoked = await client.delete(path + "/" + issued.json()["id"], headers=admin_headers())
                    assert revoked.status_code == 204
                job = await execute(worker)
                assert job["id"] == submitted.json()["id"]
                assert job["status"] == ("completed" if change == "none" else "failed"), job.get("error")
                if change in ("target", "evals"):
                    await auth.aset_role_scopes(role.id, grants)
    finally:
        db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("async_db", [False, True])
@pytest.mark.parametrize("durable,cancel", [(False, False), (True, False), (True, True)])
async def test_live_suite_comparison(postgres_url, async_db, durable, cancel):
    from agno.db.postgres import AsyncPostgresDb
    from tests.unit.os.routers.test_eval_comparisons import exercise_comparison

    db = (AsyncPostgresDb if async_db else PostgresDb)(db_url=postgres_url)
    try:
        await exercise_comparison(db, durable=durable, cancel=cancel)
    finally:
        if async_db:
            await db.close()
        else:
            db.close()
