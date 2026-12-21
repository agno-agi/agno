"""Archive hides a Company record and can be restored; delete removes it for good."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS, CompanyConfig
from agno.os.scopes import get_default_scope_mappings


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def client(request, tmp_path):
    cls = AsyncSqliteDb if request.param else SqliteDb
    db = cls(db_file=str(tmp_path / "company.db"))
    app = AgentOS(db=db, company=CompanyConfig(), telemetry=False).get_app()
    with TestClient(app) as client:
        yield client
    if request.param:
        asyncio.run(db.close())
    else:
        db.close()


@pytest.fixture
def system(tmp_path):
    db = SqliteDb(db_file=str(tmp_path / "company.db"))
    os = AgentOS(db=db, agents=[Agent(id="reader", telemetry=False)], company=CompanyConfig(), telemetry=False)
    with TestClient(os.get_app()) as client:
        yield client, db
    db.close()


def _goal(client, name="SDK"):
    return client.post("/company/goals", json={"name": name}).json()


def _project(client, goal_id=None, name="Launch"):
    response = client.post("/company/projects", json={"goal_id": goal_id, "name": name})
    assert response.status_code == 201, response.text
    return response.json()


def _task(client, goal_id=None, project_id=None, title="Ship"):
    response = client.post("/company/tasks", json={"goal_id": goal_id, "project_id": project_id, "title": title})
    assert response.status_code == 201, response.text
    return response.json()


def _ids(client, path, **params):
    return [row["id"] for row in client.get(path, params=params).json()["data"]]


def _set_status(db, task_id, status):
    table = db._get_table(table_type="tasks")
    with db.Session() as sess, sess.begin():
        sess.execute(table.update().where(table.c.id == task_id).values(status=status))


@pytest.mark.parametrize("resource", ["goals", "projects", "tasks"])
def test_archive_can_be_restored_and_delete_cannot(client, resource):
    goal = _goal(client)
    project = _project(client, goal["id"])
    task = _task(client, goal["id"], project["id"])
    record = {"goals": goal, "projects": project, "tasks": task}[resource]
    path = f"/company/{resource}/{record['id']}"

    archived = client.post(path + "/archive")
    assert archived.status_code == 200, archived.text
    assert isinstance(archived.json()["deleted_at"], int)
    assert client.get(path).status_code == 404
    assert client.post(path + "/archive").status_code == 404
    assert client.get(path, params={"include_deleted": True}).status_code == 200

    restored = client.post(path + "/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["deleted_at"] is None
    assert client.get(path).status_code == 200

    assert client.delete(path).status_code == 204
    assert client.get(path, params={"include_deleted": True}).status_code == 404
    assert client.post(path + "/restore").status_code == 404
    assert client.delete(path).status_code == 404


def test_archived_record_can_be_deleted(client):
    task = _task(client)
    path = "/company/tasks/" + task["id"]
    assert client.post(path + "/archive").status_code == 200
    assert client.delete(path).status_code == 204
    assert client.get(path, params={"include_deleted": True}).status_code == 404


def test_goal_delete_removes_what_is_inside_it(system):
    client, db = system
    goal, kept = _goal(client), _goal(client, "Docs")
    project = _project(client, goal["id"])
    task = _task(client, goal["id"], project["id"])
    loose = _task(client, goal["id"], title="In the Default Project")
    other = _task(client, kept["id"])
    source = client.post(
        "/company/sources",
        json={"goal_id": goal["id"], "type": "github", "reference": "acme/sdk", "config": {"kinds": ["issues"]}},
    )
    assert source.status_code == 201, source.text
    routine = client.post(
        "/company/routines",
        json=dict(goal_id=goal["id"], name="intake", template="intake", executor_type="agent", executor_id="reader"),
    )
    assert routine.status_code == 201, routine.text
    evidence = [dict(source_id=source.json()["id"], link="https://github.com/acme/sdk/issues/1", content_hash="abc")]
    db.create_finding(
        dict(id="found", goal_id=goal["id"], finding="Exports were requested", created_at=1, evidence=evidence)
    )

    assert client.delete("/company/goals/" + goal["id"]).status_code == 204

    deleted = {"include_deleted": True}
    assert client.get("/company/goals/" + goal["id"], params=deleted).status_code == 404
    assert client.get("/company/projects/" + project["id"], params=deleted).status_code == 404
    assert client.get("/company/tasks/" + task["id"], params=deleted).status_code == 404
    assert client.get("/company/tasks/" + loose["id"], params=deleted).status_code == 404
    assert client.get("/company/routines/" + routine.json()["id"], params=deleted).status_code == 404
    assert db.get_source(source.json()["id"], include_deleted=True) is None
    assert db.get_findings(goal_id=goal["id"])[1] == 0
    # Another Goal and the Default Project are untouched.
    assert client.get("/company/tasks/" + other["id"]).status_code == 200
    assert client.get("/company/projects/default").status_code == 200


@pytest.mark.parametrize("resource", ["goals", "projects"])
def test_active_task_refuses_archive_and_delete(system, resource):
    client, db = system
    goal = _goal(client)
    project = _project(client, goal["id"])
    task = _task(client, goal["id"], project["id"])
    _set_status(db, task["id"], "ready")
    path = f"/company/{resource}/{goal['id'] if resource == 'goals' else project['id']}"

    for refused in (client.post(path + "/archive"), client.delete(path)):
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["tasks"] == [{"id": task["id"], "title": "Ship"}]
    assert client.get(path).status_code == 200
    assert client.get("/company/tasks/" + task["id"]).status_code == 200


def test_task_in_progress_refuses_delete(system):
    client, db = system
    task = _task(client)
    _set_status(db, task["id"], "in_progress")
    refused = client.delete("/company/tasks/" + task["id"])
    assert refused.status_code == 409, refused.text
    assert "Cancel its run" in refused.json()["detail"]
    assert client.get("/company/tasks/" + task["id"]).status_code == 200


def test_default_project_refuses_archive_and_delete(client):
    assert client.post("/company/projects/default/archive").status_code == 409
    assert client.delete("/company/projects/default").status_code == 409
    assert client.get("/company/projects/default").status_code == 200


def test_project_delete_removes_its_tasks(client):
    project = _project(client)
    task = _task(client, project_id=project["id"])
    kept = _task(client)
    assert client.delete("/company/projects/" + project["id"]).status_code == 204
    assert client.get("/company/tasks/" + task["id"], params={"include_deleted": True}).status_code == 404
    assert client.get("/company/tasks/" + kept["id"]).status_code == 200


@pytest.mark.parametrize("resource", ["goals", "projects", "tasks"])
def test_bulk_delete_answers_for_each_record(client, resource):
    create = {"goals": _goal, "projects": _project, "tasks": _task}[resource]
    first, second = create(client)["id"], create(client)["id"]
    path = "/company/" + resource

    response = client.request("DELETE", path, json={"ids": [first, "missing", first, second]})
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert [(row["id"], row["status_code"]) for row in results] == [(first, 204), ("missing", 404), (second, 204)]
    assert first not in _ids(client, path, include_deleted=True)
    assert second not in _ids(client, path, include_deleted=True)

    assert client.request("DELETE", path, json={"ids": []}).status_code == 422
    assert client.request("DELETE", path, json={"ids": [first], "force": True}).status_code == 422


def test_bulk_delete_reports_a_refused_record_and_deletes_the_rest(system):
    client, db = system
    busy, idle = _task(client), _task(client)
    _set_status(db, busy["id"], "in_progress")
    response = client.request("DELETE", "/company/tasks", json={"ids": [busy["id"], idle["id"]]})
    assert [row["status_code"] for row in response.json()["results"]] == [409, 204]
    assert _ids(client, "/company/tasks", include_deleted=True) == [busy["id"]]


def test_bulk_delete_keeps_the_results_when_one_record_fails(system, monkeypatch):
    client, db = system
    first, broken, last = _task(client), _task(client), _task(client)
    purge = db.permanently_delete_company_record

    def fail_once(kind, record_id):
        if record_id == broken["id"]:
            raise RuntimeError("database is away")
        return purge(kind, record_id)

    monkeypatch.setattr(db, "permanently_delete_company_record", fail_once)
    response = client.request("DELETE", "/company/tasks", json={"ids": [first["id"], broken["id"], last["id"]]})
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert [row["status_code"] for row in results] == [204, 500, 204]
    assert results[1]["detail"] == "Internal server error"


def test_goal_delete_stops_when_its_routines_cannot_be_read(system, monkeypatch):
    client, db = system
    goal = _goal(client)

    def unreadable(*args, **kwargs):
        raise ConnectionError("schedules are away")

    monkeypatch.setattr(db, "get_schedules", unreadable)
    with pytest.raises(ConnectionError):
        client.delete(f"/company/goals/{goal['id']}")
    monkeypatch.undo()
    # The Goal is still there, archived, and deleting it again finishes the job.
    assert _ids(client, "/company/goals", show="archived") == [goal["id"]]
    assert client.delete(f"/company/goals/{goal['id']}").status_code == 204
    assert _ids(client, "/company/goals", show="all") == []


@pytest.mark.parametrize("resource", ["goals", "projects", "tasks"])
def test_bulk_archive_answers_for_each_record(client, resource):
    create = {"goals": _goal, "projects": _project, "tasks": _task}[resource]
    first, second = create(client)["id"], create(client)["id"]
    path = "/company/" + resource

    response = client.post(path + "/archive", json={"ids": [first, "missing", first, second]})
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert [(row["id"], row["status_code"]) for row in results] == [(first, 200), ("missing", 404), (second, 200)]
    assert set(_ids(client, path, show="archived")) == {first, second}
    # Archived records can be restored, and archiving one twice is refused for that record only.
    assert client.post(f"{path}/{first}/restore").status_code == 200
    again = client.post(path + "/archive", json={"ids": [second, first]}).json()["results"]
    assert [row["status_code"] for row in again] == [404, 200]

    assert client.post(path + "/archive", json={"ids": []}).status_code == 422


def test_bulk_archive_reports_a_refused_record_and_archives_the_rest(system):
    client, db = system
    busy, idle = _goal(client), _goal(client)
    task = _task(client, goal_id=busy["id"])
    _set_status(db, task["id"], "in_progress")
    response = client.post("/company/goals/archive", json={"ids": [busy["id"], idle["id"]]})
    assert [row["status_code"] for row in response.json()["results"]] == [409, 200]
    assert _ids(client, "/company/goals", show="archived") == [idle["id"]]


def test_bulk_archive_routines(system):
    client, _ = system
    goal = _goal(client)
    body = dict(goal_id=goal["id"], template="intake", executor_type="agent", executor_id="reader")
    first = client.post("/company/routines", json={**body, "name": "intake"}).json()["id"]
    second = client.post("/company/routines", json={**body, "name": "triage"}).json()["id"]
    response = client.post("/company/routines/archive", json={"ids": [first, "missing", second]})
    assert [row["status_code"] for row in response.json()["results"]] == [200, 404, 200]
    assert set(_ids(client, "/company/routines", show="archived")) == {first, second}
    assert _ids(client, "/company/routines") == []


@pytest.mark.parametrize("resource", ["goals", "projects", "tasks"])
def test_show_lists_active_archived_or_all(client, resource):
    create = {"goals": _goal, "projects": _project, "tasks": _task}[resource]
    active, archived = create(client)["id"], create(client)["id"]
    path = "/company/" + resource
    assert client.post(f"{path}/{archived}/archive").status_code == 200

    assert _ids(client, path, show="archived") == [archived]
    assert archived not in _ids(client, path)
    assert active in _ids(client, path)
    assert {active, archived} <= set(_ids(client, path, include_deleted=True))
    assert {active, archived} <= set(_ids(client, path, show="all"))
    assert archived not in _ids(client, path, show="active")
    # show wins when the older flag is sent with it.
    assert _ids(client, path, show="archived", include_deleted=True) == [archived]
    assert archived not in _ids(client, path, show="active", include_deleted=True)
    assert client.get(path, params={"show": "deleted"}).status_code == 422


def test_source_archive_delete_sort_and_show(system):
    client, db = system
    goal = _goal(client)
    body = {"goal_id": goal["id"], "type": "github", "reference": "acme/sdk"}
    first = client.post("/company/sources", json={**body, "config": {"kinds": ["issues"]}}).json()["id"]
    second = client.post("/company/sources", json={**body, "config": {"kinds": ["pull_requests"]}}).json()["id"]
    table = db._get_table(table_type="sources")
    with db.Session() as sess, sess.begin():
        sess.execute(table.update().where(table.c.id == first).values(created_at=1, updated_at=9))
        sess.execute(table.update().where(table.c.id == second).values(created_at=2, updated_at=3))

    assert _ids(client, "/company/sources") == [second, first]
    assert _ids(client, "/company/sources", sort_order="asc") == [first, second]
    assert _ids(client, "/company/sources", sort_by="updated_at") == [first, second]

    archived = client.post(f"/company/sources/{first}/archive")
    assert archived.status_code == 200, archived.text
    assert isinstance(archived.json()["deleted_at"], int)
    assert _ids(client, "/company/sources") == [second]
    assert _ids(client, "/company/sources", show="archived") == [first]
    assert client.post(f"/company/sources/{first}/restore").status_code == 200

    assert client.delete(f"/company/sources/{first}").status_code == 204
    assert _ids(client, "/company/sources", include_deleted=True) == [second]
    assert client.delete(f"/company/sources/{first}").status_code == 404


def test_routines_show_archived_and_bulk_delete(system):
    client, _ = system
    goal = _goal(client)
    body = dict(goal_id=goal["id"], template="intake", executor_type="agent", executor_id="reader")
    archived = client.post("/company/routines", json={**body, "name": "intake"}).json()["id"]
    active = client.post("/company/routines", json={**body, "name": "triage"}).json()["id"]
    assert client.post(f"/company/routines/{archived}/archive").status_code == 200

    assert _ids(client, "/company/routines", show="archived") == [archived]
    assert _ids(client, "/company/routines") == [active]

    response = client.request("DELETE", "/company/routines", json={"ids": [archived, "missing", active]})
    assert response.status_code == 200, response.text
    assert [row["status_code"] for row in response.json()["results"]] == [204, 404, 204]
    assert _ids(client, "/company/routines", include_deleted=True) == []


def test_findings_sort_order(system):
    client, db = system
    db.create_finding(dict(id="old", finding="Exports were requested", created_at=1))
    db.create_finding(dict(id="new", finding="Imports were requested", created_at=2))
    assert _ids(client, "/company/findings") == ["new", "old"]
    assert _ids(client, "/company/findings", sort_order="asc") == ["old", "new"]
    assert client.get("/company/findings", params={"sort_order": "sideways"}).status_code == 422


def test_attention_sort_order_and_filters(system):
    client, db = system
    goal = _goal(client)
    project = _project(client, goal["id"])
    db.create_finding(dict(id="old", finding="Exports were requested", created_at=1))
    db.create_finding(dict(id="new", finding="Imports were requested", created_at=2))

    def items(**params):
        response = client.get("/company/attention/items", params={"view": "all", **params})
        assert response.status_code == 200, response.text
        return [row["record_id"] for row in response.json()["data"]]

    assert items(record_type="finding") == ["old", "new"]
    assert items(record_type="finding", sort_order="desc") == ["new", "old"]
    assert items(record_type="task") == []
    # A Project created here waits for approval, so it is the one item of its Project.
    assert items(project_id=project["id"]) == [project["id"]]
    assert items(record_type="project") == [project["id"]]
    assert items(project_id="missing") == []
    counts = client.get("/company/attention/counts", params={"view": "all", "record_type": "finding"}).json()
    assert counts["total_count"] == 2


def test_archive_and_bulk_delete_routes_have_scopes():
    scopes = get_default_scope_mappings(company=True)
    for resource in ("goals", "projects", "tasks", "sources"):
        assert scopes[f"POST /company/{resource}/*/archive"] == [f"{resource}:delete"]
        # Deleting for good is an administrator's action, as it is for Routines.
        assert scopes[f"DELETE /company/{resource}/*"] == ["agent_os:admin"]
    for resource in ("goals", "projects", "tasks"):
        assert scopes[f"POST /company/{resource}/archive"] == [f"{resource}:delete"]
    assert scopes["POST /company/routines/archive"] == ["routines:delete", "schedules:delete"]
    for resource in ("goals", "projects", "tasks", "routines"):
        assert scopes[f"DELETE /company/{resource}"] == ["agent_os:admin"]
