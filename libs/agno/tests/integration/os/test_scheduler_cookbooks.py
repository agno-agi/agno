"""Verify that local scheduler previews stay isolated from recurring work."""

import runpy
import sys
from pathlib import Path

import pytest

from agno.agent import Agent
from agno.os import AgentOS
from agno.scheduler import ScheduleManager

EXAMPLE = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/12_scheduler/scheduler_tools_agent.py"


@pytest.mark.parametrize("args", [[], ["--demo"], ["--serve"]])
def test_scheduler_preview_is_disposable(args, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(EXAMPLE), *args])
    databases = []

    def lose_response(planner, *args, **kwargs):
        databases.append(Path(planner.db.db_engine.url.database))
        planner.tools[0](cron="0 9 * * *")
        (schedule,) = ScheduleManager(planner.db).list()
        assert schedule.cron == "0 9 * * *"
        assert schedule.endpoint == "/agents/daily-brief/runs"
        assert schedule.payload["message"]
        raise TimeoutError("lost response")

    def inspect_server(server, *, app, host, port):
        assert not server._scheduler_enabled
        assert host == "127.0.0.1"
        planner, writer = server.agents
        assert writer.id == "daily-brief" and not writer.tools
        lose_response(planner)

    monkeypatch.setattr(Agent, "print_response", lose_response)
    monkeypatch.setattr(AgentOS, "serve", inspect_server)
    with pytest.raises(TimeoutError, match="lost response"):
        runpy.run_path(str(EXAMPLE), run_name="__main__")
    assert len(databases) == 1
    assert not databases[0].exists()


@pytest.mark.parametrize("script", ["schedule_eval_suite.py", "preview_schedule.py"])
def test_local_preview_never_dispatches(script, monkeypatch, tmp_path, capsys):
    path = EXAMPLE.with_name(script)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "agno.db.postgres", None)
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setattr(AgentOS, "serve", lambda *args, **kwargs: pytest.fail("Started a worker"))
    monkeypatch.setattr(sys, "argv", [str(path)])
    runpy.run_path(str(path), run_name="__main__")
    output = capsys.readouterr().out
    assert "Enabled False" in output and "Runs 0" in output
    if script == "schedule_eval_suite.py":
        assert "/eval-suites/nightly-math-quality/runs" in output
    assert not list(tmp_path.rglob("*.db"))


def test_eval_recurrence_needs_server_key(monkeypatch):
    path = EXAMPLE.with_name("schedule_eval_suite.py")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", [str(path), "--minute"])
    with pytest.raises(SystemExit, match="OPENAI_API_KEY"):
        runpy.run_path(str(path), run_name="__main__")
