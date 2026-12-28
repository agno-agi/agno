from agno.db.in_memory import InMemoryDb
from agno.db.json import JsonDb
from agno.session import AgentSession


def test_in_memory_db_upsert_sessions_preserves_updated_at():
    db = InMemoryDb()
    sessions = [
        AgentSession(session_id="A", agent_id="test", created_at=1700000000, updated_at=1700000900),
        AgentSession(session_id="B", agent_id="test", created_at=1700000020, updated_at=1700000500),
    ]
    db.upsert_sessions(sessions, preserve_updated_at=True)
    rows = db.get_sessions(sort_by="updated_at", sort_order="desc")
    assert [(s.session_id, s.updated_at) for s in rows] == [("A", 1700000900), ("B", 1700000500)]


def test_json_db_upsert_sessions_preserves_updated_at(tmp_path):
    db = JsonDb(db_path=str(tmp_path))
    sessions = [
        AgentSession(session_id="A", agent_id="test", created_at=1700000000, updated_at=1700000900),
        AgentSession(session_id="B", agent_id="test", created_at=1700000020, updated_at=1700000500),
    ]
    db.upsert_sessions(sessions, preserve_updated_at=True)
    reloaded = JsonDb(db_path=str(tmp_path))
    rows = reloaded.get_sessions(sort_by="updated_at", sort_order="desc")
    assert [(s.session_id, s.updated_at) for s in rows] == [("A", 1700000900), ("B", 1700000500)]
