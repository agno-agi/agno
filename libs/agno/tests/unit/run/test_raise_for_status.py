"""Status checks are opt-in, including workflow step checks."""

import pytest

from agno.exceptions import RunStatusError
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from agno.workflow import Condition, Step, StepOutput, Workflow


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


def completed(*steps):
    return WorkflowRunOutput.from_dict(
        {"run_id": "run-42", "session_id": "session-1", "status": "COMPLETED", "step_results": list(steps)}
    )


def test_expected_steps_match_in_order_without_mutation():
    run = completed(
        {"step_name": "fetch", "success": True},
        {"step_name": "publish", "success": True},
    )
    before = run.to_dict()
    run.raise_for_status(expected_steps=("fetch", "publish"))
    for expected in ([], ["fetch"], ["fetch", "process", "publish"], ["publish", "fetch"], ["other", "publish"]):
        with pytest.raises(RunStatusError) as exc:
            run.raise_for_status(expected_steps=expected)
        assert exc.value.run_id == "run-42" and exc.value.status is RunStatus.completed
        assert exc.value.failed_steps == []
        assert repr(expected) in str(exc.value) and "['fetch', 'publish']" in str(exc.value)
    assert run.to_dict() == before


@pytest.mark.parametrize("fields", [{}, {"step_results": None}, {"step_results": []}])
def test_empty_expected_steps_require_no_returned_steps(fields):
    run = WorkflowRunOutput.from_dict({"status": "COMPLETED", **fields})
    run.raise_for_status(expected_steps=[])
    with pytest.raises(RunStatusError, match="publish"):
        run.raise_for_status(expected_steps=["publish"])


def test_expected_steps_handle_missing_results_on_direct_output():
    run = WorkflowRunOutput(status=RunStatus.completed, step_results=None)
    for check_steps in (True, False):
        with pytest.raises(RunStatusError, match="publish"):
            run.raise_for_status(expected_steps=["publish"], check_steps=check_steps)
        run.raise_for_status(expected_steps=[], check_steps=check_steps)
    assert run.step_results is None


def test_expected_steps_accept_a_condition_that_skipped_its_steps():
    ran = []
    gate = Condition(name="publish", evaluator=lambda _: False, steps=[Step(name="send", executor=ran.append)])
    run = Workflow(name="release", steps=[gate], telemetry=False).run("go")
    run.raise_for_status(expected_steps=["publish"])
    assert not ran and "skipped" in run.step_results[0].content


def test_expected_steps_reject_duplicate_and_grouped_results():
    step = {"step_name": "publish", "success": True}
    for run in (completed(step, step), completed([step])):
        run.raise_for_status()
        with pytest.raises(RunStatusError, match="publish"):
            run.raise_for_status(expected_steps=["publish"], check_steps=False)


@pytest.mark.parametrize("fields", [{}, {"success": False}, {"success": None}, {"success": "true"}, {"success": 1}])
@pytest.mark.parametrize("check_steps", [True, False])
def test_expected_steps_require_wire_success(fields, check_steps):
    run = completed({"step_name": "publish", **fields})
    with pytest.raises(RunStatusError, match="run-42.*explicit success.*publish") as exc:
        run.raise_for_status(expected_steps=["publish"], check_steps=check_steps)
    assert exc.value.failed_steps == (run.failed_steps if check_steps else [])
    run.raise_for_status(expected_steps=None, check_steps=False)


@pytest.mark.parametrize("kind", ["Parallel", "Condition", "Loop"])
def test_expected_steps_only_name_the_top_level(kind):
    run = completed(
        {
            "step_name": "group",
            "step_type": kind,
            "success": True,
            "steps": [{"step_name": "inner", "success": False, "error": "failed inside"}],
        }
    )
    with pytest.raises(RunStatusError, match="inner.*failed inside") as exc:
        run.raise_for_status(expected_steps=["group"])
    assert exc.value.failed_steps == run.failed_steps
    run.raise_for_status(expected_steps=["group"], check_steps=False)
    with pytest.raises(RunStatusError, match="inner.*group"):
        run.raise_for_status(expected_steps=["inner"], check_steps=False)


@pytest.mark.parametrize("status", list(RunStatus))
def test_expected_steps_still_require_completed_run(status):
    run = WorkflowRunOutput.from_dict({"status": status.value, "step_results": [{"step_name": "ok", "success": True}]})
    if status is RunStatus.completed:
        run.raise_for_status(expected_steps=["ok"])
    else:
        with pytest.raises(RunStatusError, match=status.value):
            run.raise_for_status(expected_steps=["ok"], check_steps=False)


@pytest.mark.parametrize("invalid", ["step", b"step", {"step"}, {"step": True}, 1, [None], ["step", 1]])
def test_invalid_expected_steps(invalid):
    with pytest.raises(TypeError, match="expected_steps"):
        completed().raise_for_status(expected_steps=invalid)


@pytest.mark.asyncio
@pytest.mark.parametrize("cls", [RunOutput, TeamRunOutput, WorkflowRunOutput])
async def test_async_status_checks(cls):
    run = cls(run_id="r", session_id="s", status=RunStatus.completed)
    await run.araise_for_status()
    run.status = RunStatus.cancelled
    with pytest.raises(RunStatusError) as exc:
        await run.araise_for_status()
    assert exc.value.status is RunStatus.cancelled


@pytest.mark.asyncio
async def test_async_workflow_checks_forward_options():
    run = WorkflowRunOutput(status=RunStatus.completed, step_results=[StepOutput(step_name="first", success=False)])
    await run.araise_for_status(check_steps=False)
    with pytest.raises(RunStatusError):
        await run.araise_for_status(check_steps=False, expected_steps=["second"])
