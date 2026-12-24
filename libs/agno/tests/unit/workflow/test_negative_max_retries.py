"""Validation of negative max_retries on workflow Step."""

import pytest

from agno.workflow import Step, Workflow


def work(step_input):
    return "hello"


@pytest.mark.parametrize("max_retries", [-1, -5])
def test_step_rejects_negative_max_retries(max_retries: int):
    with pytest.raises(ValueError, match="max_retries"):
        Step(name="s", executor=work, max_retries=max_retries)


def test_step_zero_max_retries_still_runs_once():
    step = Step(name="s", executor=work, max_retries=0)
    result = Workflow(name="w", steps=[step]).run(input="x")
    assert result.content == "hello"
