"""Keep the Company OS quickstart local and idempotent."""

import runpy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

QUICKSTART = Path(__file__).resolve().parents[5] / "cookbook/08_company_os/00_quickstart"


@pytest.fixture(autouse=True)
def local_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "AGNO_API_KEY", "OS_SECURITY_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)


def test_goal_survives_restart_without_duplicates(tmp_path):
    factory = runpy.run_path(str(QUICKSTART / "first_goal.py"))["app"]
    assert not list(tmp_path.rglob("*.db"))
    for _ in range(2):
        with TestClient(factory()) as client:
            response = client.get("/company/goals/documentation")
            assert response.status_code == 200
            assert "installation guide" in response.json()["objective"]
            goals = client.get("/company/goals").json()["data"]
            assert [goal["id"] for goal in goals] == ["documentation"]


def test_plan_release_leaves_work_unstarted(capsys):
    runpy.run_path(str(QUICKSTART / "plan_release.py"), run_name="__main__")
    output = capsys.readouterr().out
    assert "Review executor: miniagent" in output
    assert "Project: Publish release notes proposed" in output
    assert "Task: Draft release notes backlog" in output
