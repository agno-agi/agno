"""Status checks are opt-in, including workflow step checks."""

import pytest

from agno.exceptions import RunStatusError
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from agno.workflow import Step, StepOutput, Workflow


@pytest.mark.parametrize("cls", [RunOutput, TeamRunOutput, WorkflowRunOutput])
@pytest.mark.parametrize("status", list(RunStatus))
def test_statuses(cls, status):
    run = cls(run_id="r", session_id="s", status=status, content="detail")
    if status is RunStatus.completed:
        assert run.raise_for_status() is None
        return
    with pytest.raises(RunStatusError) as exc:
        run.raise_for_status()
    assert exc.value.status is status
    assert exc.value.run_id == "r" and exc.value.session_id == "s"
    assert status.value in str(exc.value)
    if status is RunStatus.error:
        assert "detail" in str(exc.value)


@pytest.mark.parametrize(
    "fields,expected",
    [
        ({}, None),
        ({"success": None}, None),
        ({"success": "true"}, None),
        ({"success": 1}, None),
        ({"success": False}, False),
        ({"success": True}, True),
    ],
)
def test_step_evidence(fields, expected):
    step = StepOutput.from_dict(fields)
    assert step.success == fields.get("success", True)
    assert step.explicit_success is expected
    assert StepOutput.from_dict(step.to_dict()).explicit_success is expected
    run = WorkflowRunOutput(status=RunStatus.completed, step_results=[step])
    if expected is False:
        with pytest.raises(RunStatusError):
            run.raise_for_status()
    else:
        run.raise_for_status()


def test_nested_parallel_and_loop_failures():
    run = WorkflowRunOutput.from_dict(
        {
            "status": "COMPLETED",
            "step_results": [
                [
                    {"step_type": "Condition", "success": True, "steps": []},
                    {
                        "step_type": "Parallel",
                        "success": False,
                        "steps": [
                            {"step_name": "index", "success": False, "error": "unavailable"},
                            {
                                "step_type": "Loop",
                                "steps": [
                                    {"step_name": "write", "success": False},
                                    {"step_name": "write", "success": True},
                                ],
                            },
                            {"step_name": "review", "success": False, "is_paused": True},
                        ],
                    },
                ]
            ],
        }
    )
    assert [step.step_name for step in run.failed_steps] == ["index", "write"]
    with pytest.raises(RunStatusError, match="index.*unavailable") as exc:
        run.raise_for_status()
    assert exc.value.failed_steps == run.failed_steps
    run.raise_for_status(check_steps=False)
    run.status = RunStatus.paused
    with pytest.raises(RunStatusError, match="PAUSED"):
        run.raise_for_status(check_steps=False)


def test_retried_and_intentionally_skipped_steps():
    attempts = []

    def recover(step_input):
        attempts.append(1)
        if len(attempts) == 1:
            raise ValueError("retry")
        return StepOutput(content="ok")

    def optional(step_input):
        raise ValueError("optional lookup failed")

    workflow = Workflow(
        steps=[
            Step(name="Recover", executor=recover, max_retries=1),
            Step(name="Optional", executor=optional, max_retries=0, skip_on_failure=True),
        ],
        telemetry=False,
    )
    run = workflow.run(input="go")
    assert len(attempts) == 2 and run.status is RunStatus.completed
    assert [step.error for step in run.failed_steps] == ["optional lookup failed"]
    run.raise_for_status(check_steps=False)
    with pytest.raises(RunStatusError, match="optional lookup failed"):
        run.raise_for_status()


def test_legacy_step_can_still_record_a_failure():
    step = StepOutput.from_dict({"step_name": "old"})
    assert step.success is True and step.explicit_success is None
    step.success = False
    assert StepOutput.from_dict(step.to_dict()).explicit_success is False
