"""SQLite task table and optional-method defaults."""

import pytest

from agno.company import CompanyManager
from agno.db.in_memory import InMemoryDb
from agno.db.sqlite import SqliteDb


def test_task_storage(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "tasks.db"))
    m = CompanyManager(db)
    try:
        parent = m.create(name="SDK")
        project = m.create_project(goal_id=parent["id"], name="Release")
        m.transition_project(project_id=project["id"], target="active", reason="Approved")
        record = m.create_task(goal_id=parent["id"], title="Work", project_id=project["id"], user_id="alice")
        assert db.get_task(record["id"], user_id="alice") == record
        assert db.delete_task(record["id"], user_id="bob") is False
        assert db.delete_task(record["id"], user_id="alice") is True
        assert db.restore_task(record["id"], user_id="alice")["deleted_at"] is None
    finally:
        db.close()


def test_unsupported_task_methods():
    db = InMemoryDb()
    for method, args in [
        ("create_task", ({},)),
        ("get_task", ("id",)),
        ("get_tasks", ()),
        ("update_task", ("id",)),
        ("delete_task", ("id",)),
        ("restore_task", ("id",)),
        ("transition_task", ("id", "cancelled", "Stop")),
    ]:
        with pytest.raises(NotImplementedError, match="Company tasks not supported"):
            getattr(db, method)(*args)


def test_accepted_task_must_return_to_backlog_before_rescoping(tmp_path):
    from agno.agent import Agent
    from agno.registry import Registry

    db = SqliteDb(db_file=str(tmp_path / "tasks.db"))
    try:
        manager = CompanyManager(db, registry=Registry(agents=[Agent(id="writer", db=db)]))
        goal = manager.create(name="Documentation", user_id="alice")
        project = manager.create_project(goal_id=goal["id"], name="Guide")
        manager.transition_project(project_id=project["id"], target="active", reason="Approved")
        task = manager.create_task(project_id=project["id"], title="Revise guide", user_id="alice")
        manager.create_task(project_id=project["id"], title="Record demo", user_id="bob")
        assert manager.list_tasks()[1] == 2
        assert manager.list_tasks(user_id="alice")[0] == [task]

        def accept():
            return manager.transition_task(
                task_id=task["id"],
                target="ready",
                reason="Brief approved",
                accepted_by="alice",
                executor_type="agent",
                executor_id="writer",
            )

        assert accept()["accepted_by"] == "alice"
        with pytest.raises(ValueError, match="Backlog"):
            manager.update_task(task["id"], executor_id="other")
        manager.transition_task(task_id=task["id"], target="backlog", reason="Clarify", accepted_by="alice")
        manager.update_task(task["id"], brief="Add Windows instructions")
        assert accept()["brief"] == "Add Windows instructions"
        for status in ("in_progress", "in_review", "done"):
            manager.transition_task(task_id=task["id"], target=status, reason="Approved", accepted_by="alice")
        assert manager.list_tasks(status="done")[1] == 1
        assert manager.delete_task(task["id"], user_id="alice")
        assert manager.get_task(task["id"]) is None
        restored = manager.restore_task(task["id"], user_id="alice")
        assert restored["status"] == "done"
        assert restored["brief"] == "Add Windows instructions"
    finally:
        db.close()
