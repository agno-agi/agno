"""Check local entry points before any external service is configured."""

import json
import runpy
import sys
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/13_observability"


def test_trace_request_is_json_without_storage(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    path = EXAMPLES / "filtering.py"
    monkeypatch.setattr(sys, "argv", [str(path), "--request"])
    script = runpy.run_path(str(path), run_name="__main__")
    body = json.loads(capsys.readouterr().out)
    assert body == {"filter": script["trace_filter"](), "group_by": "run"}
    assert body["filter"]["op"] == "AND"
    assert not (tmp_path / "tmp").exists()


def test_missing_clickhouse_config_stops_before_setup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CLICKHOUSE_USER", raising=False)
    monkeypatch.setitem(sys.modules, "agno.db.clickhouse", None)
    with pytest.raises(ValueError, match="CLICKHOUSE_USER"):
        runpy.run_path(str(EXAMPLES / "traces_to_clickhouse.py"))["app"]()
    assert not (tmp_path / "tmp").exists()
