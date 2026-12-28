"""Offline checks for the Team cookbook."""

import json
import runpy
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

TEAMS = Path(__file__).resolve().parents[2] / "03_teams"


@pytest.mark.parametrize("limit", [2, 3, 20, 21])
def test_research_brief_before_search(monkeypatch, capsys, limit):
    path = TEAMS / "03_structured_input_output/input_schema.py"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(sys.modules, "agno.tools.hackernews", None)
    monkeypatch.setitem(sys.modules, "agno.tools.websearch", None)
    monkeypatch.setattr(
        sys, "argv", [str(path), "--validate-only", "--max-sources", str(limit)]
    )
    if limit in (2, 21):
        with pytest.raises(ValidationError, match="max_sources"):
            runpy.run_path(str(path), run_name="__main__")
    else:
        runpy.run_path(str(path), run_name="__main__")
        brief = json.loads(capsys.readouterr().out)
        assert brief["max_sources"] == limit
        assert brief["include_recent_only"] is True
