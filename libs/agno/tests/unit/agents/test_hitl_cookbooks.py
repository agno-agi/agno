"""Exercise the cookbook's review decisions with no API key or network."""

import runpy
from pathlib import Path

import pytest

from agno.tools.function import UserFeedbackOption, UserFeedbackQuestion

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/02_agents/09_human_in_the_loop"


def test_only_an_approved_report_is_published(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    demo = runpy.run_path(str(EXAMPLES / "side_effecting_tool_approval.py"))
    reports = demo["published_reports"]

    demo["run_case"](approve=False)
    assert reports == []
    demo["run_case"](approve=True)
    assert reports == ["Weekly status"]
    assert capsys.readouterr().out.count("Before review []") == 2


@pytest.mark.parametrize(
    "multiple,answers,expected",
    [
        (False, ["", "1,2", "0", "2"], ["Park"]),
        (True, ["3", "1,x", "2,1,2"], ["Park", "Museum"]),
    ],
)
def test_feedback_uses_valid_numbered_choices(multiple, answers, expected, monkeypatch):
    demo = runpy.run_path(str(EXAMPLES / "user_feedback.py"))
    question = UserFeedbackQuestion(
        question="Which visits?",
        options=[UserFeedbackOption(label="Museum"), UserFeedbackOption(label="Park")],
        multi_select=multiple,
    )
    choices = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt: next(choices))
    assert demo["choose"](question) == expected
