"""Check local grading and keep failed answers away from paid judges."""

import asyncio
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2] / "20_evals"


def test_return_policy_offline(capsys):
    runpy.run_path(str(ROOT / "00_quickstart/score_answer.py"), run_name="__main__")
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "FAIL: missing /returns"
    assert lines[-1] == "PASS"


@pytest.fixture
def grading(monkeypatch):
    agent = MagicMock()
    judge = MagicMock()
    judge.arun_with_output = AsyncMock()
    for module, exports in {
        "agno.agent": {"Agent": lambda **kwargs: agent},
        "agno.team": {"Team": lambda **kwargs: agent},
        "agno.models.openai": {"OpenAIResponses": MagicMock()},
        "agno.db.sqlite": {"SqliteDb": MagicMock()},
        "agno.eval.accuracy": {
            "AccuracyEval": lambda **kwargs: judge,
            "AccuracyAgentResponse": MagicMock(),
        },
    }.items():
        monkeypatch.setitem(sys.modules, module, SimpleNamespace(**exports))
    return agent, judge


@pytest.mark.parametrize(
    "script",
    [
        "accuracy_eval_metrics",
        "accuracy_team",
        "accuracy_with_tools",
        "check_answer",
        "compare_decimals",
        "db_logging",
        "evaluator_agent",
    ],
)
@pytest.mark.parametrize("failed", [True, False], ids=["error", "blank"])
def test_incomplete_answer_skips_judge(grading, script, failed):
    agent, judge = grading
    answer = agent.run.return_value
    answer.content = "Provider rejected the request" if failed else "   "
    if failed:
        answer.raise_for_status.side_effect = RuntimeError(answer.content)

    with pytest.raises(RuntimeError, match=answer.content if failed else "empty"):
        runpy.run_path(str(ROOT / f"02_accuracy/{script}.py"), run_name="__main__")
    judge.run_with_output.assert_not_called()
    judge.evaluate_answer.assert_not_called()
    judge.run.assert_not_called()


def test_async_failure_stops_before_grading(grading):
    agent, judge = grading
    agent.arun = AsyncMock()
    agent.arun.return_value.raise_for_status = MagicMock(
        side_effect=RuntimeError("Provider rejected the request")
    )
    lesson = runpy.run_path(str(ROOT / "02_accuracy/check_answer.py"))
    with pytest.raises(RuntimeError, match="Provider rejected"):
        asyncio.run(lesson["run_trials"](3))
    judge.arun_with_output.assert_not_awaited()
