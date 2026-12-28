"""Verify local Company OS examples without starting scheduled work."""

import runpy
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/08_company_os"
QUICKSTART = EXAMPLES / "00_quickstart"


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


@pytest.mark.parametrize(
    "script,setting",
    [
        ("04_sources/slack_threads.py", "SLACK_CHANNEL"),
        ("06_findings/slack_findings.py", "AGENTOS_PROACTIVE_CHANNEL"),
    ],
)
@pytest.mark.parametrize("value", [None, "   "])
def test_slack_requires_an_explicit_test_channel(script, setting, value, tmp_path, monkeypatch):
    if value is None:
        monkeypatch.delenv(setting, raising=False)
    else:
        monkeypatch.setenv(setting, value)
    factory = runpy.run_path(str(EXAMPLES / script))["app"]
    with pytest.raises(ValueError, match=setting):
        factory()
    assert not list(tmp_path.rglob("*.db"))


@pytest.mark.parametrize(
    "script,routine,enabled",
    [
        ("04_sources/github_issues.py", "sdk-bugs.bug-intake", True),
        ("05_routines/custom_routine.py", "documentation.review-release", True),
        ("05_routines/weekly_review.py", "documentation.weekly-review", False),
        ("06_findings/pilot_review.py", "pilots.review-pilot", True),
    ],
)
def test_local_routine_registration(script, routine, enabled, tmp_path, monkeypatch):
    from agno.scheduler import SchedulePoller

    # Inspect the declarations without polling, fetching sources or running a model.
    monkeypatch.setattr(SchedulePoller, "start", AsyncMock())
    monkeypatch.setattr(SchedulePoller, "stop", AsyncMock())
    factory = runpy.run_path(str(EXAMPLES / script))["app"]
    assert not list(tmp_path.rglob("*.db"))
    with TestClient(factory()) as client:
        response = client.get("/company/routines")
        assert response.status_code == 200
        (record,) = response.json()["data"]
        assert record["name"] == routine
        assert record["enabled"] is enabled
        assert client.get("/company/tasks").json()["data"] == []
    if script.endswith("github_issues.py"):
        with TestClient(factory(from_chat=True)) as client:
            assert client.get("/company/goals").json()["data"] == []
            assert client.get("/company/routines").json()["data"] == []
