from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import jwt
import pytest
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.db.schemas.tasks import task_run_id
from agno.db.sqlite import AsyncSqliteDb, SqliteDb
from agno.os import AgentOS, CompanyConfig
from agno.os.config import AuthorizationConfig

SECRET = "company-attention-test-key-long-enough"
ROOT = "/company/attention"


def headers(user, *scopes):
    claims = {"sub": user, "aud": "attention-test", "scopes": list(scopes)}
    return {"Authorization": "Bearer " + jwt.encode(claims, SECRET, algorithm="HS256")}


def seed(db):
    db.create_goal({"id": "release", "name": "Release", "created_at": 1})
    for project_id, status in (("default", "active"), ("launch", "proposed")):
        if not db.get_project(project_id):
            db.create_project(
                dict(id=project_id, name=project_id, status=status, goal_id=None, created_at=1, transitions=[])
            )
    base = dict(goal_id=None, project_id="default", transitions=[], created_at=1, user_id="creator")
    for name, fields in {
        "routine": dict(status="backlog", origin="routine", routine_id="intake", goal_id="release"),
        "blocked": dict(status="backlog", project_id="launch"),
        "failed": dict(status="in_progress", result={"status": "ERROR", "content": "Build failed"}),
        "review": dict(status="in_review", result={"status": "COMPLETED"}),
        "cancelled": dict(status="in_review", result={"status": "CANCELLED"}),
    }.items():
        db.create_task({**base, **fields, "id": name, "title": name})
    for name, initiator in (("personal", {"started_by": "alice"}), ("legacy", {})):
        job = task_run_id(name, 2)
        db.create_task(
            {
                **base,
                "id": name,
                "title": name,
                "status": "in_review",
                "job_id": job,
                "executor_type": "agent",
                "executor_id": "worker",
                "transitions": [{"attempt": 1, "started_by": "bob"}, {"attempt": 2, **initiator}],
                "result": {"status": "COMPLETED", "run_id": job, "needs_input": "Which branch?"},
            }
        )


@pytest.fixture(params=[SqliteDb, AsyncSqliteDb])
def client_db(tmp_path, request):
    path = str(tmp_path / "attention.db")
    writer = SqliteDb(db_file=path)
    seed(writer)
    db = request.param(db_file=path)
    os = AgentOS(
        id="attention-test",
        db=db,
        agents=[Agent(id="worker", name="Worker", db=db), Agent(id="editor", name="Editor", db=db)],
        company=CompanyConfig(),
        authorization=True,
        authorization_config=AuthorizationConfig(verification_keys=[SECRET], algorithm="HS256", user_isolation=True),
        telemetry=False,
    )
    with TestClient(os.get_app()) as client:
        yield client, writer
    writer.close()


def test_queue_and_board(client_db):
    client, _ = client_db
    reader = headers("alice", "tasks:read", "projects:read")

    def queue(auth, **params):
        found = client.get(ROOT + "/items", params=params, headers=auth)
        assert found.status_code == 200, found.text
        body = found.json()
        counts = client.get(ROOT + "/counts", params=params, headers=auth).json()
        assert counts["total_count"] == sum(counts["by_kind"].values()) == body["meta"]["total_count"]
        return body

    team = queue(reader, view="team")
    assert [r["record_id"] for r in team["data"]] == ["failed", "legacy", "review", "routine", "launch"]
    assert queue(reader, limit=2, page=2)["data"] == team["data"][2:4]
    assert [r["record_id"] for r in queue(reader, goal_id="release")["data"]] == ["routine"]
    assert [r["record_id"] for r in queue(reader, kind="needs_input")["data"]] == ["legacy"]
    assert queue(reader, view="shared") == team
    admin = headers("admin", "agent_os:admin")
    all_rows = queue(admin, view="all")["data"]
    assert {r["record_id"] for r in all_rows} == {r["record_id"] for r in team["data"]} | {"personal"}
    assert queue(admin, view="all", limit=2, page=2)["data"] == all_rows[2:4]
    filtered = queue(admin, view="all", creator_type="routine", creator_id="intake", goal_id="release")["data"]
    assert [(r["record_id"], r["created_by"], r["waiting_on_user_id"]) for r in filtered] == [
        ("routine", {"type": "routine", "id": "intake"}, None)
    ]
    assert not queue(headers("bob", "projects:read"), view="all", creator_id="intake")["data"]
    unknown = queue(admin, view="all", creator_type="unknown")["data"]
    assert [r["record_id"] for r in unknown] == ["launch"]
    others = queue(headers("bob", "tasks:read"), view="all", creator_type="user", kind="needs_input")["data"]
    assert [(r["record_id"], r["waiting_on_user_id"]) for r in others] == [("legacy", None), ("personal", "alice")]
    assert others[1]["created_by"] == {"type": "user", "id": "creator"}
    assert [action["name"] for action in others[1]["actions"]] == ["open"]
    personal = queue(reader, view="me")["data"]
    assert [(r["record_id"], r["question"]) for r in personal] == [("personal", "Which branch?")]
    assert personal[0]["actions"] == [{"name": "open", "label": "Open Task", "attempt": None}]
    assert not queue(headers("bob", "tasks:read"), view="me", user_id="alice")["data"]
    assert queue(headers("bob", "projects:read"))["meta"]["total_count"] == 1
    assert queue(headers("bob", "tasks:read"))["meta"]["total_count"] == 4
    for path in ("items", "counts"):
        assert client.get(f"{ROOT}/{path}", headers=headers("bob", "sources:read")).status_code == 403
        assert client.get(f"{ROOT}/{path}").status_code == 401
    assert client.get("/company/projects?goal_id=release", headers=reader).json()["data"] == []
    assert [r["id"] for r in client.get("/company/tasks?goal_id=release", headers=reader).json()["data"]] == ["routine"]
    assert "routine" in {
        r["id"] for r in client.get("/company/tasks?project_id=default", headers=reader).json()["data"]
    }


def test_answer_only_once(client_db):
    client, db = client_db
    writer = headers("alice", "tasks:read", "tasks:write", "agents:worker:run")
    path = ROOT + "/items?view=me"
    denied = headers("alice", "tasks:read", "tasks:write", "agents:other:run")
    assert len(client.get(path, headers=denied).json()["data"][0]["actions"]) == 1
    row = client.get(path, headers=writer).json()["data"][0]
    action = row["actions"][1]
    assert action == {"name": "answer", "label": "Answer and return to Ready", "attempt": 2}
    transition = f"/company/tasks/{row['record_id']}/transitions"
    payload = {"target": "ready", "attempt": action["attempt"], "reason": "Use main"}
    assert client.post(transition, json=payload, headers=denied).status_code == 403
    gate = Barrier(2)

    def answer(user):
        gate.wait(timeout=10)
        return client.post(
            transition,
            json={**payload, "reason": user + " answered"},
            headers=headers(user, "tasks:read", "tasks:write", "agents:worker:run"),
        )

    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(answer, ["alice", "bob"]))
    assert sorted(r.status_code for r in answers) == [200, 409], [r.text for r in answers]
    saved = db.get_task(row["record_id"])
    assert saved["status"] == "ready"
    assert saved["job_id"] == task_run_id(row["record_id"], 2)
    replies = [t for t in saved["transitions"] if t.get("answers")]
    assert len(replies) == 1
    winner = ["alice", "bob"][next(i for i, r in enumerate(answers) if r.status_code == 200)]
    assert replies[0]["reason"] == winner + " answered"
    assert replies[0]["answers"] == {"attempt": 2, "question": "Which branch?"}
    assert client.get(path, headers=writer).json()["meta"]["total_count"] == 0


def test_answer_after_cancellation(client_db):
    client, db = client_db
    writer = headers("alice", "tasks:read", "tasks:write", "agents:worker:run")
    row = client.get(ROOT + "/items?view=me", headers=writer).json()["data"][0]
    attempt = next(action["attempt"] for action in row["actions"] if action["name"] == "answer")
    path = f"/company/tasks/{row['record_id']}/transitions"
    cancelled = client.post(
        path, json={"target": "cancelled", "reason": "Work withdrawn"}, headers=headers("bob", "tasks:write")
    )
    assert cancelled.status_code == 200, cancelled.text
    before = db.get_task(row["record_id"])

    late = client.post(path, json={"target": "ready", "attempt": attempt, "reason": "Use main"}, headers=writer)
    assert late.status_code == 409, late.text
    assert before["status"] == "cancelled"
    assert db.get_task(row["record_id"]) == before


@pytest.mark.parametrize("automatic", [True, None, False], ids=["automatic", "legacy", "manual"])
def test_routine_outcome_and_manual_retry(client_db, automatic):
    client, db = client_db
    action = db.transition_task(
        "routine",
        "ready",
        "Authorized Routine proposal",
        accepted_by="alice",
        executor_type="agent",
        executor_id="worker",
        expected_updated_at=db.get_task("routine")["updated_at"],
        auto_accept={"routine_id": "intake"},
    )

    def check_view(user, view, expected):
        params = {"view": view, "goal_id": "release"}
        reader = headers(user, "tasks:read")
        listed = client.get(ROOT + "/items", params=params, headers=reader)
        assert listed.status_code == 200, listed.text
        assert [row["record_id"] for row in listed.json()["data"]] == expected
        counts = client.get(ROOT + "/counts", params=params, headers=reader).json()
        assert counts["total_count"] == counts["by_kind"]["failed"] == len(expected)

    started = db.start_task_run("routine", 1, action["transitions"], user_id="alice", automatic_dispatch=automatic)
    failed = db.complete_task_run("routine", started["job_id"], {"status": "ERROR", "content": "Build failed"})
    check_view("alice", "me", ["routine"] if automatic is False else [])
    check_view("alice", "team", [] if automatic is False else ["routine"])

    retry = db.start_task_run("routine", 2, failed["transitions"], user_id="bob", automatic_dispatch=False)
    db.complete_task_run("routine", retry["job_id"], {"status": "ERROR", "content": "Retry failed"})
    check_view("bob", "me", ["routine"])
    filtered = client.get(
        ROOT + "/items", params={"view": "all", "creator_id": "intake"}, headers=headers("alice", "tasks:read")
    ).json()["data"]
    assert [(r["created_by"], r["waiting_on_user_id"]) for r in filtered] == [
        ({"type": "routine", "id": "intake"}, "bob")
    ]
    check_view("alice", "me", [])
    check_view("bob", "team", [])


def test_reassigned_task_review_belongs_to_team(client_db):
    client, _ = client_db
    writer = headers("alice", "tasks:read", "tasks:write", "agents:editor:run")
    path = "/company/tasks/personal/transitions"
    moved = client.post(
        path,
        headers=writer,
        json={"target": "ready", "executor_type": "agent", "executor_id": "editor", "reason": "Hand over to editor"},
    )
    assert moved.status_code == 200, moved.text
    review = client.post(path, headers=writer, json={"target": "in_review", "reason": "Review the handover"})
    assert review.status_code == 200, review.text
    assert review.json()["job_id"] is None
    for view, expected in (("me", set()), ("team", {"personal", "review"})):
        params = {"view": view, "kind": "in_review"}
        rows = client.get(ROOT + "/items", headers=writer, params=params).json()
        assert {row["record_id"] for row in rows["data"]} == expected
        counts = client.get(ROOT + "/counts", headers=writer, params=params).json()
        assert rows["meta"]["total_count"] == counts["by_kind"]["in_review"] == len(expected)


def test_legacy_adapter_and_filtered_task_counts(tmp_path):
    class LegacyDb(SqliteDb):
        def get_attention_candidates(self, *, projects, tasks, goal_id=None):
            return super().get_attention_candidates(projects=projects, tasks=tasks, goal_id=goal_id)

    db = LegacyDb(db_file=str(tmp_path / "legacy.db"))
    seed(db)
    with TestClient(AgentOS(db=db, company=CompanyConfig(), telemetry=False).get_app()) as client:
        assert client.get(ROOT + "/items").status_code == 200

        def unexpected_read(*args, **kwargs):
            pytest.fail("Counting Task proposals must not read Findings")

        db.get_attention_findings = unexpected_read
        assert client.get(ROOT + "/counts", params={"kind": "proposed"}).json()["total_count"] == 1
    db.close()


def test_existing_task_metadata_is_preserved(client_db):
    client, db = client_db
    task = db.get_task("routine")
    db.create_task({**task, "id": "legacy-task", "metadata": {"finding_id": 42}})
    reader = headers("alice", "tasks:read")
    single = client.get("/company/tasks/legacy-task", headers=reader)
    listing = client.get("/company/tasks", headers=reader)
    assert single.status_code == listing.status_code == 200
    listed = next(row for row in listing.json()["data"] if row["id"] == "legacy-task")
    for row in (single.json(), listed):
        assert row["metadata"] == {"finding_id": 42}
        assert row["finding_id"] is None
