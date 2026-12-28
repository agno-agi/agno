"""Check integration examples without hosted providers."""

import runpy
import sys
from pathlib import Path

import pytest

INTEGRATIONS = Path(__file__).resolve().parents[2] / "92_integrations"


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("standalone_memory_surreal.py", ["Enjoys tennis", "After: ['Jane Mary Doe']"]),
        (
            "memory_search_surreal.py",
            [
                "first_n ['The user hikes on weekends.']",
                "last_n ['The user reads science fiction at night.']",
            ],
        ),
    ],
)
def test_embedded_memories(script, expected, monkeypatch, capsys, tmp_path):
    pytest.importorskip("surrealdb")
    path = INTEGRATIONS / "surrealdb" / script
    monkeypatch.syspath_prepend(str(path.parent))
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", [str(path)])
    runpy.run_path(str(path), run_name="__main__")
    output = capsys.readouterr().out
    for line in expected:
        assert line in output


def test_monitor_preview_never_starts_a_job(monkeypatch, capsys):
    path = INTEGRATIONS / "parallel/competitive_intel_monitor.py"
    monkeypatch.setenv("PARALLEL_API_KEY", "fixture")
    monkeypatch.setitem(sys.modules, "agno.tools.parallel", None)
    monkeypatch.setattr(sys, "argv", [str(path)])
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(path), run_name="__main__")
    assert result.value.code == 0
    assert "No request made" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("flags", "method"),
    [
        (["--list"], "list_monitors"),
        (["--events", "sample"], "get_monitor_events"),
        (["--create"], "create_monitor"),
    ],
)
def test_monitor_executes_only_the_selected_action(flags, method, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    path = INTEGRATIONS / "parallel/competitive_intel_monitor.py"
    tools = Mock()
    getattr(tools, method).return_value = "{}"
    provider = SimpleNamespace(ParallelTools=Mock(return_value=tools))
    monkeypatch.setenv("PARALLEL_API_KEY", "fixture")
    monkeypatch.setitem(sys.modules, "agno.tools.parallel", provider)
    monkeypatch.setattr(sys, "argv", [str(path), *flags])
    runpy.run_path(str(path), run_name="__main__")
    assert [call[0] for call in tools.method_calls] == [method]
    if method == "get_monitor_events":
        tools.get_monitor_events.assert_called_once_with(monitor_id="sample")


def test_notary_preview_works_without_provider(monkeypatch, capsys):
    path = INTEGRATIONS / "agentsystems_notary/record_run.py"
    monkeypatch.setitem(sys.modules, "agentsystems_notary", None)
    monkeypatch.setattr(sys, "argv", [str(path)])
    runpy.run_path(str(path), run_name="__main__")
    output = capsys.readouterr().out
    assert "S3" in output and "Arweave" in output
    assert "Preview only. No requests made." in output
