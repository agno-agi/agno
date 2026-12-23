"""Read a live comparison from a different client, then reopen it without the suite."""

import asyncio
import json
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from agno.agent import Agent
from agno.client import AgentOSClient
from agno.db.base import AsyncBaseDb
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.eval import Case, CaseResult, EvalSuite, SuiteResult
from agno.eval.metrics import CompletionTime, Cost, FirstText
from agno.job_queue import QueueConfig
from agno.metrics import RunMetrics
from agno.os import AgentOS
from agno.os.job_queue import QueueWorker, resolve_queue_store
from agno.run.agent import RunCompletedEvent, RunContentEvent, RunOutput
from agno.run.base import RunStatus
from agno.scorer import OutputScorer


async def exercise_comparison(db, durable=False, cancel=False):
    target = Agent(id="docs", db=db, telemetry=False)
    suite = EvalSuite(
        "docs",
        agent=target,
        cases=[Case("first", "a", tags=["lookup"]), Case("second", "b")],
        metrics=[FirstText(50), CompletionTime(), Cost(max_cost=0.03)],
        scorers=[OutputScorer(name="answer", required="ok")],
    )
    server = AgentOS(db=db, agents=[target], evals=[suite], telemetry=False)
    app = server.get_app()
    if durable:
        config = QueueConfig(durable=True, db=db)
        worker = QueueWorker(resolve_queue_store(config, db), lambda *args: target, config, authorization_app=app)
        worker._resolve_eval_suite_handles = lambda: (server.dbs, server._agents, server._teams, server._eval_suites)
        app.state.queue_worker = worker
    blocked, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def answer(*args, **kwargs):
        calls.append(kwargs["input"])
        if len(calls) == 4:
            blocked.set()
            await release.wait()
        text = "ok protected original" if len(calls) < 3 else ("wrong" if len(calls) == 3 else "ok")
        yield RunContentEvent(content=text, run_id=str(len(calls)))
        yield RunCompletedEvent(content=text, run_id=str(len(calls)))
        yield RunOutput(
            content=text,
            metrics=RunMetrics(cost=0.02),
            status=RunStatus.completed,
            model="actual-model",
            run_id=str(len(calls)),
        )

    client = AgentOSClient("http://test")
    reader = AgentOSClient("http://test")
    async with (
        AsyncClient(transport=ASGITransport(app=app)) as writer,
        AsyncClient(transport=ASGITransport(app=app)) as other,
    ):
        with (
            patch.object(Agent, "arun", side_effect=answer),
            patch("agno.client.os.get_default_async_client", return_value=writer) as http,
        ):
            assert not (await client.list_eval_runs(suite_id="docs")).data
            assert len((await client.list_eval_suites())[0].cases) == 2
            base = await client.run_eval_suite("docs")
            assert not base.eval_input.get("baseline_run_id") and "comparison" not in base.eval_data
            assert base.eval_data["id"] == base.id
            assert base.eval_data["by_tag"]["lookup"][0]["count"] == 1
            assert base.eval_data["measurements"][2]["passed"] is True
            assert base.eval_data["spend"]["total_cost"]["subtotal"] == 0.04
            routing = {"db_id": db.id, "table": db.eval_table_name}
            accepted = await client.run_eval_suite("docs", baseline_run_id=base.id, background=True, **routing)
            assert accepted.eval_data["comparison"]["counts"] == {"pending": 2}
            if durable:
                job = await worker.store.claim_job(worker.worker_id, worker.config.lock_grace_seconds)
                task = asyncio.create_task(worker._execute_claimed(job))
            http.return_value = other
            try:
                await asyncio.wait_for(blocked.wait(), 5)
                snapshot = await reader.get_eval_run(accepted.id, **routing)
                data = snapshot.eval_data
                assert data["summary"]["status"] == "RUNNING" and data["summary"]["total"] == 2
                assert len(data["cases"]) == 1 and data["summary"]["completed"] == 1
                assert data["id"] == accepted.id
                assert data["measurements"][0]["count"] == 1
                assert data["measurements"][2]["passed"] is None
                assert "protected original" not in json.dumps(data)
                live = await reader.get_eval_run_comparison(accepted.id, **routing)
                assert live.summary.counts == {"regressed": 1, "pending": 1}
                assert live.summary.model_dump() == data["comparison"]
                assert live.cases[0].baseline.output == "ok protected original"
                assert live.cases[1].candidate.status == "PENDING"
                if cancel:
                    await reader.cancel_eval_run(accepted.id, **routing)
                else:
                    release.set()
                if durable:
                    await asyncio.wait_for(task, 5)
                for _ in range(200):
                    saved = await reader.get_eval_run(accepted.id, **routing)
                    if saved.eval_data["summary"]["status"] != "RUNNING":
                        break
                    await asyncio.sleep(0.01)
                assert saved.eval_data["summary"]["status"] == ("CANCELLED" if cancel else "FAIL")
                assert len((await reader.list_eval_runs(suite_id="docs", **routing)).data) == 2
                assert not (await reader.list_eval_runs(suite_id="other", **routing)).data
            finally:
                release.set()
    # A fresh server has no registered suite or running task to consult.
    reopened = AgentOS(db=db, telemetry=False).get_app()
    async with AsyncClient(transport=ASGITransport(app=reopened)) as fresh:
        with patch("agno.client.os.get_default_async_client", return_value=fresh):
            final = await reader.get_eval_run_comparison(accepted.id, **routing)
    with patch.object(reader, "_get", return_value=final.model_dump()) as get:
        assert reader.get_eval_run_comparison_sync(accepted.id, baseline_run_id=base.id, **routing) == final
        get.assert_called_once_with(
            f"/eval-runs/{accepted.id}/comparison", params={"baseline_run_id": base.id, **routing}, headers=None
        )
    assert final.summary.model_dump() == saved.eval_data["comparison"]
    assert final.summary.counts == {"regressed": 1, ("skipped" if cancel else "unchanged"): 1}
    assert saved.eval_data["measurements"][0]["count"] == (1 if cancel else 2)
    assert final.summary.paired["reader_cost"]["count"] == (1 if cancel else 2)
    if cancel:
        assert "first_text_ms" not in final.summary.paired
    else:
        assert final.summary.paired["first_text_ms"]["count"] == 1
    assert calls == ["a", "b", "a", "b"]
    if not cancel:

        def restore(run):
            return SuiteResult(
                results=[CaseResult._from_dict(c) for c in run.eval_data["cases"]],
                manifest=run.eval_data["manifest"],
                id=run.id,
            )

        assert final == restore(saved).compare(restore(base))


@pytest.mark.asyncio
@pytest.mark.parametrize("async_db", [False, True])
@pytest.mark.parametrize("cancel", [False, True])
async def test_sqlite_live_comparison(tmp_path, async_db, cancel):
    db = (AsyncSqliteDb if async_db else SqliteDb)(db_file=str(tmp_path / "eval.db"))
    try:
        await exercise_comparison(db, cancel=cancel)
    finally:
        if isinstance(db, AsyncBaseDb):
            await db.close()
        else:
            db.close()


@pytest.mark.asyncio
async def test_baselines_cannot_cross_databases_or_tables(tmp_path):
    from fastapi import FastAPI

    from agno.os.routers.evals import get_eval_router

    def store(name, table):
        return SqliteDb(db_file=str(tmp_path / (name + ".db")), id=name, eval_table=table)

    a, b, c = store("one", "first"), store("one", "second"), store("two", "first")
    target = Agent(id="docs", telemetry=False)
    suite = EvalSuite("docs", [Case("q", "question", scorers=[OutputScorer()])], agent=target)
    app = FastAPI()
    app.include_router(get_eval_router({"one": [a, b], "two": [c]}, agents=[target], eval_suites=[suite]))

    async def answer(*args, **kwargs):
        yield RunOutput(status=RunStatus.completed, content="original")

    try:
        for db in (a, b, c):
            db._get_table("evals", create_table_if_not_found=True)
        with patch.object(Agent, "arun", side_effect=answer) as run:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
                url = "/eval-suites/docs/runs"
                params = {"db_id": "one", "table": "first"}
                first = (await http.post(url, params=params)).json()
                payload = {"baseline_run_id": first["id"]}
                for other in ({"db_id": "one", "table": "second"}, {"db_id": "two", "table": "first"}):
                    assert (await http.post(url, json=payload, params=other)).status_code == 404
                    candidate = (await http.post(url, params=other)).json()
                    assert (
                        await http.get(f"/eval-runs/{candidate['id']}/comparison", params={**other, **payload})
                    ).status_code == 404
                assert run.call_count == 3
    finally:
        for db in (a, b, c):
            db.close()
