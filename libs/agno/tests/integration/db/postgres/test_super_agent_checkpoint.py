from uuid import uuid4

import pytest

from agno.os import AgentOS, OSManager
from agno.tools import tool
from tests.unit.os.test_super_agent_linked_work import Scripted


@pytest.mark.asyncio
async def test_queued_super_agent_approval_runs_the_tool_once(postgres_db_real):
    import json

    import httpx

    from agno.job_queue import QueueConfig
    from agno.job_queue.store import InMemoryQueueStore
    from agno.os.job_queue import QueueWorker

    db = postgres_db_real
    called = []

    def echo() -> str:
        """Return a greeting."""
        return "hello"

    @tool(requires_confirmation=True)
    def make_proposal() -> str:
        """Propose a new name."""
        called.append(1)
        return "name"

    model = Scripted([("echo", {}), ("make_proposal", {})])
    manager_os = AgentOS(
        db=db, manager=OSManager(model=model, tools=[echo, make_proposal], access_docs=False), telemetry=False
    )
    app = manager_os.get_app()
    manager = manager_os.manager
    queue = QueueWorker(
        InMemoryQueueStore(),
        lambda kind, component_id, *a, **k: manager.deep_copy(),
        QueueConfig(durable=True),
        authorization_app=app,
    )
    app.state.queue_worker = queue
    session_id = str(uuid4())

    async def consume():
        job = await queue.store.claim_job(queue.worker_id, queue.config.lock_grace_seconds)
        assert job
        await queue._execute_claimed(job)
        return await queue.store.get_job(job["id"])

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        result = await client.post(
            "/teams/" + manager.id + "/runs",
            data=dict(
                message="Propose a name", user_id="alice", session_id=session_id, background="true", stream="false"
            ),
        )
        assert result.status_code == 202, result.text
        paused = await consume()
        assert paused["status"] == "paused", paused
        run_id = paused["id"]
        saved = db.get_run(run_id)
        assert saved.checkpoint_owner is None
        # A PAUSED row written by the previous version can still carry the foreground stamp.
        assert db.update_run_if_matches(
            run_id=run_id,
            session_id=session_id,
            user_id="alice",
            expected={"status": "PAUSED"},
            fields={"checkpoint_owner": "legacy-owner"},
        )
        req = saved.requirements[0]
        req.confirm()
        result = await client.post(
            "/teams/" + manager.id + "/runs/" + run_id + "/continue",
            data=dict(
                user_id="alice",
                session_id=session_id,
                background="true",
                stream="false",
                requirements=json.dumps([req.to_dict()]),
            ),
        )
        assert result.status_code == 202, result.text
        final = await consume()
        assert final["status"] == "completed" and called == [1], final
        assert db.get_run(run_id).checkpoint_owner is None


def _run_postgres_owner(url, directory, pipe):
    import tempfile

    from sqlalchemy import create_engine, text

    from agno.db.postgres import PostgresDb
    from agno.run._checkpoint_owner import checkpoint_owner

    tempfile.tempdir = str(directory)
    engine = create_engine(url, pool_size=1, max_overflow=0, pool_timeout=1, isolation_level="AUTOCOMMIT")
    db = PostgresDb(db_engine=engine)
    try:
        owner = checkpoint_owner(db)
        assert owner and checkpoint_owner(db) == owner
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT 1")) == 1
        pipe.send(owner)
        pipe.recv()
    finally:
        db.close()


def test_postgres_distinguishes_a_live_worker_from_a_killed_worker(postgres_db_real, tmp_path, monkeypatch):
    import multiprocessing

    from agno.run._checkpoint_owner import checkpoint_owner_exited

    monkeypatch.setenv("AGNO_CHECKPOINT_OWNER_DIR", str(tmp_path / "owners"))
    ctx = multiprocessing.get_context("spawn")
    receiver, sender = ctx.Pipe()
    worker = ctx.Process(
        target=_run_postgres_owner,
        args=(postgres_db_real.db_engine.url.render_as_string(hide_password=False), tmp_path, sender),
    )
    worker.start()
    sender.close()
    try:
        assert receiver.poll(30)
        owner = receiver.recv()
        assert not checkpoint_owner_exited(owner, postgres_db_real)
        worker.kill()
        worker.join(10)
        assert checkpoint_owner_exited(owner, postgres_db_real)
        # A worker without access to this lock directory cannot verify exit.
        monkeypatch.setenv("AGNO_CHECKPOINT_OWNER_DIR", str(tmp_path / "other-host"))
        assert not checkpoint_owner_exited(owner, postgres_db_real)
        assert not checkpoint_owner_exited("pg:123:1700000000000000", postgres_db_real)
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join(10)
        receiver.close()


def test_disconnecting_postgres_during_a_model_call_keeps_one_tool_execution(postgres_db_real, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from sqlalchemy import create_engine

    from agno.db.postgres import PostgresDb
    from agno.exceptions import RunNotContinuableError
    from agno.run.base import RunStatus

    monkeypatch.setenv("AGNO_CHECKPOINT_OWNER_DIR", str(tmp_path / "owners"))
    entered, release = Event(), Event()
    calls = []

    def record_action() -> str:
        """Record the requested action."""
        calls.append("recorded")
        return "recorded"

    class WaitingModel(Scripted):
        def invoke(self, *args, **kwargs):
            if not self.requests:
                entered.set()
                assert release.wait(30)
            return super().invoke(*args, **kwargs)

    first = postgres_db_real
    second = PostgresDb(
        db_engine=create_engine(first.db_engine.url),
        db_schema=first.db_schema,
        session_table=first.session_table_name,
        runs_table=first.runs_table_name,
    )

    def manager(db, model):
        return AgentOS(
            db=db, manager=OSManager(model=model, tools=[record_action], access_docs=False), telemetry=False
        ).manager

    run_id, session_id = str(uuid4()), str(uuid4())
    options = dict(run_id=run_id, session_id=session_id, user_id="alice")
    script = [("record_action", {})]
    with ThreadPoolExecutor(max_workers=1) as pool:
        original = pool.submit(manager(first, WaitingModel(script)).run, "Record the action", **options)
        try:
            assert entered.wait(30)
            assert second.get_run(run_id).status == RunStatus.running
            first.db_engine.dispose()
            with pytest.raises(RunNotContinuableError):
                manager(second, Scripted(script)).continue_run(**options)
        finally:
            release.set()
            second.close()
        assert original.result(timeout=30).status == RunStatus.completed
    assert calls == ["recorded"]
