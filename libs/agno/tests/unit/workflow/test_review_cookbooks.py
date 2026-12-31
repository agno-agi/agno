"""Exercise local workflow review examples with scripted terminal input."""

import runpy
import sys
from pathlib import Path

import pytest

REVIEW = Path(__file__).resolve().parents[5] / "cookbook/04_workflows/08_human_in_the_loop"


@pytest.fixture
def run_example(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    def run(name, answers, *args):
        script = REVIEW / f"{name}.py"
        replies = iter(answers)
        monkeypatch.setattr(sys, "argv", [str(script), *args])
        monkeypatch.setattr("builtins.input", lambda prompt: next(replies))
        runpy.run_path(str(script), run_name="__main__")
        assert list(replies) == []
        assert not list(tmp_path.rglob("*.db"))
        return capsys.readouterr().out

    return run


@pytest.mark.parametrize(
    "name,accepted,declined",
    [
        ("error/error_retry_skip_streaming", "Available: 12 notebooks.", "Stock count unavailable."),
        ("loop/loop_confirmation_streaming", "Items left: 0", "Batching skipped."),
    ],
)
def test_stream_resumes_the_reviewed_run(run_example, name, accepted, declined):
    for choice, expected in (("y", accepted), ("", declined)):
        output = run_example(name, [choice])
        assert "WorkflowCompleted" in output
        assert output.rstrip().endswith(expected)


def test_condition_policies(run_example):
    script = "condition/condition_on_error"
    assert "Available seats: 8" in run_example(script, ["y"])
    assert "Seat count unavailable." in run_example(script, [""])
    skipped = run_example(script, [], "--on-error", "skip")
    assert "Seats Seat lookup timed out." in skipped
    assert "Seat count unavailable." in skipped
    with pytest.raises(TimeoutError, match="Seat lookup timed out"):
        run_example(script, [], "--on-error", "fail")


def test_later_choices_keep_the_selected_branch(run_example):
    report = run_example("decision_tree/decision_tree", ["y", ""])
    assert report.endswith("Staff notes — 30 loans, with a peak of 12 in one day.\n")
    script = "decision_tree/multi_component_decision_tree"
    assert run_example(script, ["y", "y", "y"]).endswith("1. water\n2. map\n3. snacks\n")
    assert run_example(script, ["", "", ""]).endswith("Pack water, map\n")


def test_router_accepts_a_single_step_or_a_group(run_example):
    script = "router/router_nested_choices"
    assert run_example(script, ["title"]).endswith("Family Story Hour\n")
    assert run_example(script, ["listing"]).endswith("Saturday at 10 am in the reading room\n")
    with pytest.raises(SystemExit, match="Choose title or listing"):
        run_example(script, ["invalid"])
