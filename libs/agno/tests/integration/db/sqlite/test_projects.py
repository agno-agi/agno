"""SQLite project table and optional-method defaults."""

import pytest

from agno.company import CompanyManager
from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import SqliteDb


def test_project_storage(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "projects.db"))
    m = CompanyManager(db)
    try:
        parent = m.create(name="SDK")
        record = m.create_project(goal_id=parent["id"], name="Work", user_id="alice")
        assert db.get_project(record["id"], user_id="alice") == record
        assert db.delete_project(record["id"], user_id="bob") is False
        assert db.delete_project(record["id"], user_id="alice") is True
        assert db.restore_project(record["id"], user_id="alice")["deleted_at"] is None
    finally:
        db.close()


def test_unsupported_project_methods():
    db = InMemoryDb()
    for method, args in [
        ("create_project", ({},)),
        ("get_project", ("id",)),
        ("get_projects", ()),
        ("update_project", ("id",)),
        ("delete_project", ("id",)),
        ("restore_project", ("id",)),
        ("transition_project", ("id", "cancelled", "Stop")),
    ]:
        with pytest.raises(NotImplementedError, match="Company projects not supported"):
            getattr(db, method)(*args)


def test_restored_project_keeps_its_owner_and_completed_state(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "projects.db"))
    manager = CompanyManager(db)
    try:
        goal = manager.create(name="SDK", user_id="alice")
        project_id = manager.create_project(goal_id=goal["id"], name="Release", user_id="alice")["id"]
        manager.create_project(goal_id=goal["id"], name="Roadmap", user_id="bob")
        assert manager.list_projects()[1] == 2
        assert manager.list_projects(user_id="alice")[1] == 1
        manager.transition_project(project_id=project_id, target="active", reason="Ready", accepted_by="alice")
        manager.transition_project(project_id=project_id, target="done", reason="Released", accepted_by="alice")
        assert manager.list_projects(status="done")[1] == 1
        assert manager.delete_project(project_id, user_id="alice")
        assert manager.get_project(project_id) is None
        restored = manager.restore_project(project_id, user_id="alice")
        assert restored["user_id"] == "alice"
        assert restored["status"] == "done"
    finally:
        db.close()
