"""Exercise the environment lessons without an API key."""

import runpy
import sys
from dataclasses import replace
from pathlib import Path
from shutil import copyfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from agno import environments

ROOT = Path(__file__).resolve().parents[2] / "22_environments"


def test_inspect_saved_results(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    runpy.run_path(str(ROOT / "00_quickstart/inspect_rollouts.py"), run_name="__main__")
    output = capsys.readouterr().out
    assert "Scored attempts: 4" in output
    assert "Pass rate: 0.75" in output
    assert output.strip().endswith("cartons: 1 of 2 passed")
    assert not list(tmp_path.iterdir())


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "agno.models.openai",
        SimpleNamespace(OpenAIResponses=Mock(return_value=None)),
    )


@pytest.mark.parametrize(
    "lesson",
    [
        "00_quickstart/export_sft.py",
        "00_quickstart/support_triage.py",
        "08_async_rollouts/async_export.py",
        "27_verified_dataset/export_dataset.py",
        "27_verified_dataset/curate_learning_zone.py",
        "27_verified_dataset/export_manifest.py",
    ],
)
def test_empty_zone_skips_export(lesson, offline, monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    script = copyfile(ROOT / lesson, tmp_path / Path(lesson).name)
    sample = environments.EnvironmentRunResult.load(ROOT / "data/sample_rollouts.json")
    result = replace(
        sample,
        task_results=tuple(task for task in sample.task_results if task.pass_rate == 1),
    )
    assert result.n_scored == 2
    monkeypatch.setattr(environments, "run_rollouts", Mock(return_value=result))
    monkeypatch.setattr(environments, "arun_rollouts", AsyncMock(return_value=result))
    write = Mock(side_effect=AssertionError("Unexpected export"))
    monkeypatch.setattr(environments, "to_sft_jsonl", write)
    monkeypatch.setattr(environments, "ato_sft_jsonl", write)

    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 0
    assert "Existing files are unchanged" in capsys.readouterr().out
    write.assert_not_called()
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("lesson", ["reserve_inventory", "joins", "window_functions"])
def test_sql_grading_requires_exact_bounded_results(lesson, offline):
    module = runpy.run_path(str(ROOT / "22_sql_generation" / f"{lesson}.py"))
    expected = {
        "setup": "CREATE TABLE sample (x INTEGER); INSERT INTO sample VALUES (1), (2);",
        "rows": [[1]],
    }

    def grade(sql):
        run = SimpleNamespace(content=module["Query"](sql=sql))
        return module["executes_to_expected_rows"](run, expected)

    assert grade("SELECT min(x) FROM sample").passed
    assert not grade("SELECT x FROM sample ORDER BY x").passed
    assert not grade("DELETE FROM sample").passed
    # A long aggregate produces only one row, so limiting fetched rows alone is insufficient.
    expensive = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM n WHERE x < 500000) SELECT min(x) FROM n"
    assert not grade(expensive).passed


def test_score_changes_do_not_always_change_the_verdict(offline, monkeypatch, capsys):
    sample = environments.EnvironmentRunResult.load(ROOT / "data/sample_rollouts.json")
    monkeypatch.setattr("agno.scorer.JudgeScorer", Mock())
    mixed, passed = sample.task_results
    first, second = passed.attempts
    # Two different scores, both above the passing threshold.
    first = replace(first, score=replace(first.score, value=0.95))
    passed = replace(passed, attempts=(first, second))
    result = replace(sample, task_results=(mixed, passed))
    monkeypatch.setattr(environments, "run_rollouts", Mock(return_value=result))
    runpy.run_path(str(ROOT / "04_judge_scorer/numeric_rubric.py"), run_name="__main__")
    output = capsys.readouterr().out
    assert "Varying scores: ['cartons', 'total']" in output
    assert "Mixed pass and fail: ['cartons']" in output
