"""Shared agent sessions on real Postgres: member-list changes, saves and queued admissions do not undo each other."""

import threading
import time
import uuid
from typing import Optional

import pytest

from agno.db.base import SessionType
from agno.db.postgres import PostgresDb
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.session import AgentSession
from agno.session.sharing import SHARING_KEY, SessionAccessError, session_members, share_session

DB_URL = "postgresql+psycopg://ai:ai@localhost:5532/ai"


def _pg_available() -> bool:
    import socket

    try:
        with socket.create_connection(("localhost", 5532), timeout=2):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _pg_available(), reason="Postgres not available on localhost:5532")


def session(session_id: str, user_id: Optional[str] = "alice") -> AgentSession:
    return AgentSession(session_id=session_id, user_id=user_id, agent_id="a1", created_at=int(time.time()))


@pytest.fixture()
def db():
    # Unique tables: the runs table's FK binds to the session table it was created with
    suffix = uuid.uuid4().hex[:8]
    database = PostgresDb(db_url=DB_URL, session_table=f"test_share_{suffix}", runs_table=f"test_share_runs_{suffix}")
    database.upsert_session(session("team"))
    yield database
    import sqlalchemy

    engine = sqlalchemy.create_engine(DB_URL)
    with engine.begin() as conn:
        conn.execute(sqlalchemy.text(f'DROP TABLE IF EXISTS {database.db_schema}."{database.runs_table_name}"'))
        conn.execute(sqlalchemy.text(f'DROP TABLE IF EXISTS {database.db_schema}."{database.session_table_name}"'))
    engine.dispose()


def members(db: PostgresDb) -> list:
    return session_members(db.get_session(session_id="team", session_type=SessionType.AGENT))


def pending(run_id: str, user_id: Optional[str], session_id: str = "team") -> dict:
    return RunOutput(run_id=run_id, session_id=session_id, user_id=user_id, status=RunStatus.pending).to_dict()


def test_saving_an_old_copy_keeps_the_stored_members(db):
    stale = db.get_session(session_id="team", session_type=SessionType.AGENT)
    share_session(db, "team", ["bob"], user_id="alice")
    db.upsert_session(stale)
    assert members(db) == ["bob"]

    stale = db.get_session(session_id="team", session_type=SessionType.AGENT)
    stale.metadata = {"tag": "x", SHARING_KEY: {"members": ["mallory"]}}
    share_session(db, "team", [], user_id="alice")
    db.upsert_session(stale)
    stored = db.get_session(session_id="team", session_type=SessionType.AGENT)
    assert stored.metadata == {"tag": "x", SHARING_KEY: {"members": []}}


def test_null_metadata_survives_share_join_and_save(db):
    # The session above was saved with no metadata, stored as JSON null.
    share_session(db, "team", ["bob"], user_id="alice")
    assert db.add_session_member("team", "carol") is True
    assert db.add_session_member("team", "carol") is False
    db.upsert_session(session("team"))
    assert members(db) == ["bob", "carol"]


def test_concurrent_joins_all_stay(db):
    names = [f"user-{i}" for i in range(8)]
    start = threading.Barrier(len(names))

    def join(name: str) -> None:
        start.wait()
        db.add_session_member("team", name)

    threads = [threading.Thread(target=join, args=(name,)) for name in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(members(db)) == sorted(names)


def test_admission_checks_access_in_its_transaction(db):
    share_session(db, "team", ["bob"], user_id="alice")
    assert db.append_agent_run_if_absent("team", pending("r1", "bob"), "bob") is True
    assert db.append_agent_run_if_absent("team", pending("r1", "bob"), "bob") is False
    share_session(db, "team", [], user_id="alice")
    # Refused even though the run is stored: a worker's re-prepare refuses the same way.
    with pytest.raises(SessionAccessError):
        db.append_agent_run_if_absent("team", pending("r1", "bob"), "bob")
    with pytest.raises(SessionAccessError):
        db.append_agent_run_if_absent("team", pending("r2", "carol"), "carol")
    assert db.get_run("r2") is None
    assert db.append_agent_run_if_absent("missing", pending("r3", "bob"), "bob") is None


def test_an_unowned_session_is_left_for_the_caller_to_claim(db):
    db.upsert_session(session("open", None))
    assert db.append_agent_run_if_absent("open", pending("r1", "bob", "open"), "bob") is None
    assert db.append_agent_run_if_absent("open", pending("r1", None, "open"), None) is True


@pytest.mark.asyncio
async def test_a_run_unshared_after_admission_is_refused_when_the_worker_starts_it(db):
    from agno.agent import Agent
    from agno.db.schemas.jobs import QueuedJob
    from agno.job_queue.config import QueueConfig
    from agno.job_queue.store import InMemoryQueueStore
    from agno.os.job_queue import QueueWorker, aprepare_queued_run
    from tests.unit.agent.test_session_sharing import RecordingModel

    seen: list = []
    agent = Agent(id="a1", model=RecordingModel(seen), db=db)
    share_session(db, "team", ["bob"], user_id="alice")
    await aprepare_queued_run(agent, "agent", "bob-run", "team", "bob", "hi")
    share_session(db, "team", [], user_id="alice")
    store = InMemoryQueueStore()
    job = QueuedJob(id="bob-run", component_type="agent", component_id="a1", session_id="team", user_id="bob")
    await store.enqueue_job({**job.to_dict(), "payload": {"input": "hi"}})
    worker = QueueWorker(
        store=store, resolve_component=lambda *a: agent, config=QueueConfig(durable=True), worker_id="w1"
    )
    await worker._execute_claimed(await store.claim_job("w1"))

    run = db.get_run("bob-run")
    assert (run.status, run.content, run.user_id, run.error_cause) == (
        RunStatus.error,
        "Access to this session was removed before the run started",
        "bob",
        None,
    )
    ticket = await store.get_job("bob-run")
    assert ticket["status"] == "failed" and ticket["error"].startswith("permanent:")
    assert seen == []
