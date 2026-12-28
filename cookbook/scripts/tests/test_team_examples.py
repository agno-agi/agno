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


@pytest.mark.parametrize(
    "project, expected, excluded",
    [
        ("general", "release owner", "store review"),
        ("mobile", "store review", "release owner"),
        ("desktop", "No checklist", "store review"),
    ],
)
def test_release_preview_without_a_team(
    monkeypatch, capsys, project, expected, excluded
):
    from agno.team import Team

    path = TEAMS / "04_knowledge/team_with_custom_retriever.py"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(
        Team, "__init__", lambda *a, **kw: pytest.fail("Created a team")
    )
    monkeypatch.setattr(sys, "argv", [str(path), "--search", project])
    runpy.run_path(str(path), run_name="__main__")
    output = capsys.readouterr().out
    assert expected in output and excluded not in output
