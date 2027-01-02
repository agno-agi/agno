"""Unit tests for the eval suite runner (agno.eval.suite)."""

import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

from agno.eval import suite
from agno.eval.suite import Case, CaseResult, EvalSuite, JudgeMode, SuiteResult, acli, arun_cases, cli, run_cases
from agno.models.response import ToolExecution
from agno.run.agent import RunErrorEvent, RunOutput, ToolCallCompletedEvent, ToolCallStartedEvent
from agno.run.base import RunStatus


def _counts(summary: dict) -> dict:
    """The summary's counts and status, without its duration and metrics."""
    return {key: summary[key] for key in ("total", "passed", "failed", "status")}


def _output(**kwargs):
    """RunOutput factory defaulting to status=completed, like real finished runs."""
    kwargs.setdefault("status", RunStatus.completed)
    return RunOutput(**kwargs)


class StubAgent:
    """Stands in for Agent: arun yields scripted events, then the final RunOutput.

    Mirrors the real streaming contract: in-run failures do NOT raise - the stream
    yields a RunErrorEvent and ends without the final RunOutput (emit_output=False).
    A raising `error` models pre-stream failures (e.g. input validation).
    """

    def __init__(
        self,
        *,
        id="stub-agent",
        events=(),
        output=None,
        error=None,
        delay=0.0,
        post_delay=0.0,
        tail_delay=0.0,
        emit_output=True,
    ):
        self.id = id
        self._events = list(events)
        self._output = output if output is not None else _output(content="stub response")
        self._error = error
        self._delay = delay
        self._post_delay = post_delay
        self._tail_delay = tail_delay
        self._emit_output = emit_output
        self.run_count = 0
        self.session_ids = []
        self.inputs = []
        self.run_arguments = []
        self.loops = []

    async def arun(
        self,
        *,
        input,
        stream,
        stream_events,
        yield_run_output,
        session_id,
        user_id,
        session_state,
        dependencies,
        metadata,
        knowledge_filters,
    ):
        self.run_count += 1
        self.session_ids.append(session_id)
        self.inputs.append(input)
        self.run_arguments.append(
            {
                "user_id": user_id,
                "session_state": session_state,
                "dependencies": dependencies,
                "metadata": metadata,
                "knowledge_filters": knowledge_filters,
            }
        )
        self.loops.append(asyncio.get_running_loop())
        if self._error is not None:
            raise self._error
        if self._delay:
            await asyncio.sleep(self._delay)
        for event in self._events:
            yield event
        if self._post_delay:
            await asyncio.sleep(self._post_delay)
        if self._emit_output:
            yield self._output
        if self._tail_delay:
            # Models the real generator stalling AFTER the final output (e.g. a hung
            # telemetry call in transport cleanup)
            await asyncio.sleep(self._tail_delay)


def _install_fake_evals(
    monkeypatch,
    *,
    judge_passed=True,
    judge_reason="meets the criteria",
    judge_score=None,
    judge_error=None,
    judge_delay=0.0,
    reliability_status="PASSED",
    reliability_error=None,
):
    """Replace AgentAsJudgeEval/ReliabilityEval in the suite module with fakes.

    Returns (judge_instances, reliability_instances) capturing constructor kwargs.
    """
    judge_instances = []
    reliability_instances = []

    class FakeJudgeEval:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            judge_instances.append(self)

        async def arun(self, *, input, output, run_metrics=None):
            self.input = input
            self.output = output
            self.run_metrics = run_metrics
            if judge_delay:
                await asyncio.sleep(judge_delay)
            if judge_error is not None:
                raise judge_error
            return SimpleNamespace(
                results=[SimpleNamespace(passed=judge_passed, reason=judge_reason, score=judge_score)]
            )

    class FakeReliabilityEval:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            reliability_instances.append(self)

        async def arun(self):
            if reliability_error is not None:
                raise reliability_error
            return SimpleNamespace(eval_status=reliability_status)

    monkeypatch.setattr(suite, "AgentAsJudgeEval", FakeJudgeEval)
    monkeypatch.setattr(suite, "ReliabilityEval", FakeReliabilityEval)
    return judge_instances, reliability_instances


def _make_case(agent=None, **kwargs):
    defaults = {
        "name": "sample_case",
        "input": "What is the capital of France?",
        "criteria": "Mentions Paris.",
    }
    defaults.update(kwargs)
    return Case(agent=agent if agent is not None else StubAgent(), **defaults)


# ---------------------------------------------------------------------------
# Case construction (check 1)
# ---------------------------------------------------------------------------


def test_case_without_checks_raises():
    with pytest.raises(ValueError, match="has no checks"):
        run_cases([Case(name="x", agent=StubAgent(), input="q")])


def test_case_with_falsy_checks_raises():
    # criteria="" would reach the judge with an empty rubric; expected_tool_calls=()
    # would make ReliabilityEval pass vacuously - both green-light CI while
    # verifying nothing.
    with pytest.raises(ValueError, match="has no checks"):
        run_cases([Case(name="x", agent=StubAgent(), input="q", criteria="")])
    with pytest.raises(ValueError, match="has no checks"):
        run_cases([Case(name="x", agent=StubAgent(), input="q", expected_tool_calls=())])


def test_run_cases_accepts_an_eval_suite(monkeypatch):
    # The wrapper stands in for its cases, so one file can serve a suite and run it in CI.
    _install_fake_evals(monkeypatch)
    eval_suite = EvalSuite(id="s", cases=(_make_case(name="a", tags=("smoke",)), _make_case(name="b")))

    result = run_cases(eval_suite, tag="smoke")

    assert [r.name for r in result.results] == ["a"]
    assert cli(eval_suite, argv=["--list"]) == 0


def test_judge_metrics_are_added_to_the_case_run_metrics(monkeypatch):
    # The judge gets a copy of the case's run metrics, and the payload carries the copy.
    from agno.metrics import RunMetrics

    judge_instances, _ = _install_fake_evals(monkeypatch)
    run_metrics = RunMetrics(input_tokens=10, output_tokens=5, total_tokens=15)
    case = _make_case(agent=StubAgent(output=_output(content="stub response", metrics=run_metrics)))

    result = run_cases([case])
    # The judge adds its own tokens to the copy it was given, as accumulate_eval_metrics does.
    judge_instances[0].run_metrics.total_tokens += 7

    assert judge_instances[0].run_metrics is not run_metrics
    assert result.to_dict()["cases"][0]["metrics"]["total_tokens"] == 22
    # The run itself, which a cached session holds, keeps only the agent's tokens.
    assert run_metrics.total_tokens == 15


def test_suite_summary_sums_the_case_metrics_and_each_case_links_its_run(monkeypatch):
    # The summary carries the suite's totals, as a workflow run sums its steps', and each case its run id.
    from agno.metrics import RunMetrics

    _install_fake_evals(monkeypatch)
    cases = [
        _make_case(
            name=name,
            agent=StubAgent(
                output=_output(content="ok", run_id=f"run-{name}", metrics=RunMetrics(total_tokens=tokens))
            ),
        )
        for name, tokens in (("a", 10), ("b", 5))
    ]

    payload = run_cases(cases).to_dict()

    assert payload["summary"]["metrics"]["total_tokens"] == 15
    assert payload["summary"]["duration_seconds"] == round(sum(c["duration_seconds"] for c in payload["cases"]), 3)
    assert [c["run_id"] for c in payload["cases"]] == ["run-a", "run-b"]


def test_empty_expected_tool_calls_with_criteria_skips_reliability(monkeypatch):
    # An empty tuple alongside a real criteria constructs, but must not run a
    # vacuous reliability check.
    judge_instances, reliability_instances = _install_fake_evals(monkeypatch)
    case = _make_case(expected_tool_calls=())

    result = run_cases([case]).results[0]

    assert result.judge_passed is True
    assert result.reliability_passed is None
    assert len(judge_instances) == 1
    assert reliability_instances == []


def test_case_with_either_check_constructs():
    _make_case(criteria="Mentions Paris.")
    _make_case(criteria=None, expected_tool_calls=("search_web",))


def test_judge_mode_is_a_binary_numeric_enum():
    # JudgeMode is the public, importable type; it defaults to BINARY and is a str-enum whose values
    # are AgentAsJudgeEval's scoring_strategy vocabulary.
    from agno.eval import JudgeMode as ExportedJudgeMode

    assert ExportedJudgeMode is JudgeMode
    assert (JudgeMode.BINARY, JudgeMode.NUMERIC) == ("binary", "numeric")
    assert Case(name="d", agent=StubAgent(), input="q", criteria="c").judge_mode is JudgeMode.BINARY


def test_judge_mode_accepts_enum_member_and_equal_string():
    # The enum and its equal string both construct (str-enum): JudgeMode.NUMERIC and
    # judge_mode="numeric" are interchangeable.
    _make_case(judge_mode=JudgeMode.NUMERIC, judge_threshold=8)
    _make_case(judge_mode="numeric", judge_threshold=8)


def test_invalid_judge_mode_is_rejected_at_construction():
    # A raw string bypasses the enum type, so guard it explicitly: a typo fails fast here, not
    # silently as a degraded binary run after a model call is spent.
    with pytest.raises(ValueError, match="judge_mode must be a JudgeMode"):
        _make_case(judge_mode="Numeric")


def test_numeric_threshold_out_of_range_is_rejected_at_construction():
    # A numeric judge_threshold outside 1-10 fails fast (mirroring AgentAsJudgeEval's own bound),
    # so a bad bar is caught before the run rather than surfacing as a post-run judge error.
    with pytest.raises(ValueError, match="judge_threshold must be 1-10"):
        _make_case(judge_mode=JudgeMode.NUMERIC, judge_threshold=0)
    with pytest.raises(ValueError, match="judge_threshold must be 1-10"):
        _make_case(judge_mode=JudgeMode.NUMERIC, judge_threshold=11)
    # Out of range is fine in binary mode - the threshold is never read.
    _make_case(judge_mode=JudgeMode.BINARY, judge_threshold=99)


def test_exactly_one_of_agent_or_team_required():
    # A case takes exactly one of agent/team: neither leaves nothing to run, both is ambiguous.
    from agno.agent import Agent
    from agno.team.team import Team

    with pytest.raises(ValueError, match="neither.*agent or team.*EvalSuite"):
        run_cases([Case(name="neither", input="q", criteria="c")])
    with pytest.raises(ValueError, match="provide only one of 'agent' or 'team'"):
        Case(name="both", input="q", criteria="c", agent=Agent(id="a"), team=Team(members=[Agent(id="m")]))


def test_agent_and_team_both_construct():
    # Agent and Team are both supported via their own fields; a Team routes reliability
    # through team_response=.
    from agno.agent import Agent
    from agno.team.team import Team

    Case(name="agent", agent=Agent(id="a"), input="q", criteria="c")
    Case(name="team", team=Team(members=[Agent(id="m")]), input="q", criteria="c")


def test_team_case_populates_team_id_not_agent_id(monkeypatch):
    # A team's id lands in team_id; agent_id stays None (mirrors AccuracyEval's split).
    _install_fake_evals(monkeypatch)
    case = Case(name="t", team=StubAgent(id="research-team"), input="q", criteria="c")

    result = run_cases([case]).results[0]

    assert result.team_id == "research-team"
    assert result.agent_id is None


# ---------------------------------------------------------------------------
# Selection (check 2)
# ---------------------------------------------------------------------------


def test_tag_selection_filters_cases(monkeypatch):
    _install_fake_evals(monkeypatch)
    smoke_agent, release_agent = StubAgent(), StubAgent()
    cases = [
        _make_case(agent=smoke_agent, name="smoke_case", tags=("smoke",)),
        _make_case(agent=release_agent, name="release_case", tags=("release",)),
    ]

    result = asyncio.run(arun_cases(cases, tag="smoke"))

    assert [r.name for r in result.results] == ["smoke_case"]
    assert smoke_agent.run_count == 1
    assert release_agent.run_count == 0


def test_name_selection_filters_cases(monkeypatch):
    _install_fake_evals(monkeypatch)
    cases = [_make_case(name="first"), _make_case(name="second")]

    result = run_cases(cases, name="second")

    assert [r.name for r in result.results] == ["second"]


def test_unknown_tag_returns_empty_suite(monkeypatch):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()

    result = asyncio.run(arun_cases([_make_case(agent=agent, tags=("smoke",))], tag="nope"))

    assert isinstance(result, SuiteResult)
    assert result.results == []
    assert agent.run_count == 0
    # An empty selection must not green-light a CI gate comparing == "PASS"
    assert result.status == "FAIL"
    assert result.to_dict()["summary"] == {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "status": "FAIL",
        "duration_seconds": 0.0,
        "metrics": None,
    }


# ---------------------------------------------------------------------------
# Agent errors (check 3) and run status handling
# ---------------------------------------------------------------------------


def test_agent_error_is_captured_and_suite_continues(monkeypatch):
    _install_fake_evals(monkeypatch)
    failing_agent = StubAgent(error=RuntimeError("model exploded"))
    ok_agent = StubAgent()
    cases = [
        _make_case(agent=failing_agent, name="broken"),
        _make_case(agent=ok_agent, name="fine"),
    ]

    result = run_cases(cases)

    broken, fine = result.results
    assert broken.error is not None
    assert broken.error.startswith("agent: RuntimeError")
    assert broken.passed is False
    assert fine.name == "fine"
    assert fine.passed is True
    assert ok_agent.run_count == 1


def test_streamed_run_error_event_is_recorded(monkeypatch):
    # The real streaming path never raises on in-run failure: it yields a
    # RunErrorEvent and ends without the final RunOutput.
    judge_instances, _ = _install_fake_evals(monkeypatch)
    failing_agent = StubAgent(events=[RunErrorEvent(content="rate limited by provider")], emit_output=False)
    typed_agent = StubAgent(events=[RunErrorEvent(content="boom", error_type="ModelProviderError")], emit_output=False)
    ok_agent = StubAgent()
    cases = [
        _make_case(agent=failing_agent, name="stream_error"),
        _make_case(agent=typed_agent, name="typed_error"),
        _make_case(agent=ok_agent, name="fine"),
    ]

    result = run_cases(cases)

    stream_error, typed_error, fine = result.results
    assert stream_error.error == "agent: rate limited by provider"
    assert stream_error.passed is False
    assert typed_error.error == "agent: ModelProviderError: boom"
    assert fine.passed is True
    assert len(judge_instances) == 1  # only the successful case was judged


def test_paused_run_is_not_judged(monkeypatch):
    judge_instances, _ = _install_fake_evals(monkeypatch)
    paused_output = _output(content="I have tools to execute, but I need confirmation.", status=RunStatus.paused)

    result = run_cases([_make_case(agent=StubAgent(output=paused_output))]).results[0]

    assert result.error == "agent: run paused awaiting user input"
    assert result.passed is False
    assert result.judge_passed is None
    assert judge_instances == []
    # Evidence fields are still populated for the post-mortem
    assert result.response is paused_output
    assert result.output == "I have tools to execute, but I need confirmation."


def test_cancelled_run_is_not_judged(monkeypatch):
    judge_instances, reliability_instances = _install_fake_evals(monkeypatch)
    cancelled_output = _output(content="Run cancelled by user.", status=RunStatus.cancelled)
    case = _make_case(agent=StubAgent(output=cancelled_output), expected_tool_calls=("search_web",))

    result = run_cases([case]).results[0]

    assert result.error == "agent: run cancelled"
    assert result.passed is False
    assert result.judge_passed is None
    assert result.reliability_passed is None
    assert judge_instances == []
    assert reliability_instances == []


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Task.cancelling() needed to tell a real cancel apart")
def test_cancelled_error_raised_inside_a_case_fails_only_that_case(monkeypatch):
    # A tool can raise CancelledError while the task itself is not cancelled; the suite goes on.
    _install_fake_evals(monkeypatch)
    cases = [
        _make_case(name="raises", agent=StubAgent(error=asyncio.CancelledError())),
        _make_case(name="answers", agent=StubAgent(output=_output(content="ok"))),
    ]

    results = run_cases(cases).results

    assert results[0].error == "agent: CancelledError"
    assert results[0].passed is False
    assert results[1].error is None


def test_team_labels_errors_as_team(monkeypatch):
    # A team reports failures as 'team:', not 'agent:' - the label follows team=.
    _install_fake_evals(monkeypatch)
    cancelled_output = _output(content="Run cancelled by user.", status=RunStatus.cancelled)
    case = Case(name="team_cancel", team=StubAgent(output=cancelled_output), input="q", criteria="c")

    result = run_cases([case]).results[0]

    assert result.error == "team: run cancelled"
    assert result.passed is False


def test_team_label_follows_every_error_route(monkeypatch):
    # The 'team:' label must follow team= on EVERY failure route (not just the cancelled one
    # the test above covers): a pre-stream raise, a mid-stream error event, a run that yields
    # nothing, and a non-completed final status. None may regress to 'agent:'.
    from agno.run.team import RunErrorEvent as TeamRunErrorEvent

    _install_fake_evals(monkeypatch)
    routes = {
        "team: RuntimeError: boom": StubAgent(error=RuntimeError("boom")),
        "team: member failed": StubAgent(events=[TeamRunErrorEvent(content="member failed")], emit_output=False),
        "team: no run output recorded": StubAgent(emit_output=False),
        "team: run paused awaiting user input": StubAgent(output=_output(status=RunStatus.paused)),
        "team: run ended with status RUNNING": StubAgent(output=_output(content="x", status=RunStatus.running)),
    }
    for expected, stub in routes.items():
        result = run_cases([Case(name="t", team=stub, input="q", criteria="c")]).results[0]
        assert result.error == expected, f"route {expected!r} produced {result.error!r}"
        assert result.passed is False


def test_cancelled_run_aborts_the_suite_and_records_skipped_cases(monkeypatch):
    # agno converts Ctrl-C during a run into a cancelled RunOutput instead of
    # re-raising (server-side cancel_run produces the same status) - the suite
    # must stop, and the unrun cases must stay visible in the payload rather
    # than silently disappearing from it.
    _install_fake_evals(monkeypatch)
    cancelled_agent = StubAgent(output=_output(content="cancelled", status=RunStatus.cancelled))
    never_run = StubAgent()
    cases = [
        _make_case(agent=cancelled_agent, name="interrupted"),
        _make_case(agent=never_run, name="never_run", tags=("smoke",)),
    ]
    ended = []

    result = run_cases(cases, on_case_end=lambda c, r: ended.append((c.name, r.skipped)))

    assert [r.name for r in result.results] == ["interrupted", "never_run"]
    assert never_run.run_count == 0
    assert result.status == "CANCELLED"
    skipped = result.results[1]
    assert skipped.skipped is True
    assert skipped.error == "skipped: suite aborted after cancelled run"
    assert skipped.passed is False
    assert skipped.tags == ("smoke",)
    # Hook-driven reporters must see the skipped cases too, or they silently
    # disagree with to_dict() about how many cases the suite accounted for.
    assert ended == [("interrupted", False), ("never_run", True)]
    payload = result.to_dict()
    assert _counts(payload["summary"]) == {"total": 2, "passed": 0, "failed": 2, "status": "CANCELLED"}
    assert [case["skipped"] for case in payload["cases"]] == [False, True]


def test_non_completed_status_is_not_graded(monkeypatch):
    # Allowlist, not denylist: statuses beyond the known failure modes
    # (pending/running/regenerated) must not be graded as real answers.
    judge_instances, _ = _install_fake_evals(monkeypatch)
    running_output = _output(content="partial text", status=RunStatus.running)

    result = run_cases([_make_case(agent=StubAgent(output=running_output))]).results[0]

    assert result.error == "agent: run ended with status RUNNING"
    assert result.passed is False
    assert judge_instances == []


def test_team_run_error_event_is_recorded(monkeypatch):
    # Team runs yield a distinct RunErrorEvent class with no shared base -
    # the runner must match both so the team fast-follow keeps error capture.
    from agno.run.team import RunErrorEvent as TeamRunErrorEvent

    _install_fake_evals(monkeypatch)
    agent = StubAgent(events=[TeamRunErrorEvent(content="team member failed")], emit_output=False)

    result = run_cases([_make_case(agent=agent)]).results[0]

    assert result.error == "agent: team member failed"
    assert result.passed is False


def test_workflow_run_error_event_is_recorded(monkeypatch):
    # The workflow error event carries its message in .error (not .content) and
    # shares no base with the agent's - the workflow fast-follow must not lose it.
    from agno.run.workflow import WorkflowErrorEvent

    _install_fake_evals(monkeypatch)
    agent = StubAgent(events=[WorkflowErrorEvent(error="step failed")], emit_output=False)

    result = run_cases([_make_case(agent=agent)]).results[0]

    assert result.error == "agent: step failed"
    assert result.passed is False


def test_error_and_evidence_survive_a_timeout(monkeypatch):
    # Errors and the captured RunOutput are committed at capture time: a stream
    # that stalls afterwards (hung transport cleanup) must not evaporate them
    # when wait_for cancels.
    _install_fake_evals(monkeypatch)
    agent = StubAgent(events=[RunErrorEvent(content="boom mid-stream")], post_delay=5.0, emit_output=False)

    result = run_cases([_make_case(agent=agent, timeout_seconds=1)]).results[0]

    assert result.timed_out is True
    assert result.error == "agent: boom mid-stream; timeout: exceeded 1s"


def test_output_evidence_survives_a_stall_after_the_final_output(monkeypatch):
    # The real generator can stall AFTER yielding the final RunOutput (e.g. a hung
    # telemetry call in transport cleanup). The payload evidence (output,
    # tools_called) must be committed at capture time, not extracted after the
    # stream ends.
    _install_fake_evals(monkeypatch)
    output = _output(content="the answer", tools=[ToolExecution(tool_name="search_web")])
    agent = StubAgent(output=output, tail_delay=5.0)

    result = run_cases([_make_case(agent=agent, timeout_seconds=1)]).results[0]

    assert result.timed_out is True
    assert result.output == "the answer"
    assert result.tools_called == ("search_web",)
    assert result.response is output


def test_none_status_is_recorded_not_crashed(monkeypatch):
    # A duck-typed agent may yield a final RunOutput with status=None; that must
    # fail the case, not crash the suite (the .get() default is evaluated eagerly
    # and None has no .value).
    _install_fake_evals(monkeypatch)
    cases = [
        _make_case(agent=StubAgent(output=_output(content="x", status=None)), name="none_status"),
        _make_case(name="fine"),
    ]

    result = run_cases(cases)

    none_status, fine = result.results
    assert none_status.error == "agent: run ended with status None"
    assert none_status.passed is False
    assert fine.passed is True


# ---------------------------------------------------------------------------
# Timeouts and lifecycle hooks (checks 4, 5, 6, 13)
# ---------------------------------------------------------------------------


def test_timeout_sets_flags_and_teardown_still_runs(monkeypatch):
    _install_fake_evals(monkeypatch)
    teardown_calls = []
    case = _make_case(
        agent=StubAgent(delay=5.0),
        timeout_seconds=1,
        teardown=lambda context, result: teardown_calls.append((context, result)),
    )

    result = run_cases([case]).results[0]

    assert result.timed_out is True
    assert result.error == "timeout: exceeded 1s"
    assert result.passed is False
    assert len(teardown_calls) == 1
    assert teardown_calls[0][1].timed_out is True


def test_timeout_covers_the_judge_check(monkeypatch):
    _install_fake_evals(monkeypatch, judge_delay=5.0)
    teardown_calls = []
    case = _make_case(
        timeout_seconds=1,
        teardown=lambda context, result: teardown_calls.append((context, result)),
    )

    result = run_cases([case]).results[0]

    assert result.timed_out is True
    assert result.scorer_results[0].status == "ERROR"
    assert result.scorer_results[0].reason == result.error
    assert result.error == "timeout: exceeded 1s"
    assert len(teardown_calls) == 1


def test_setup_context_is_threaded_to_teardown(monkeypatch):
    _install_fake_evals(monkeypatch)
    sentinel = object()
    received = []
    case = _make_case(
        setup=lambda: sentinel,
        teardown=lambda context, result: received.append(context),
    )

    run_cases([case])

    assert received == [sentinel]


def test_async_hooks_are_awaited(monkeypatch):
    _install_fake_evals(monkeypatch)
    received = []

    async def setup():
        return "async-context"

    async def teardown(context, result):
        received.append((context, result.name))

    result = run_cases([_make_case(setup=setup, teardown=teardown)]).results[0]

    assert received == [("async-context", "sample_case")]
    assert result.passed is True


def test_async_callable_object_hooks_are_awaited(monkeypatch):
    # iscoroutinefunction is False for instances with async __call__ - the
    # returned coroutine must still be awaited, not dropped.
    _install_fake_evals(monkeypatch)
    received = []

    class AsyncSetup:
        async def __call__(self):
            return "object-context"

    class AsyncTeardown:
        async def __call__(self, context, result):
            received.append((context, result.name))

    result = run_cases([_make_case(setup=AsyncSetup(), teardown=AsyncTeardown())]).results[0]

    assert received == [("object-context", "sample_case")]
    assert result.passed is True


def test_sync_hook_returning_coroutine_is_awaited(monkeypatch):
    _install_fake_evals(monkeypatch)
    received = []

    async def async_cleanup(context, result):
        received.append(result.name)

    result = run_cases([_make_case(teardown=lambda context, result: async_cleanup(context, result))]).results[0]

    assert received == ["sample_case"]
    assert result.passed is True


def test_teardown_error_fails_case_but_suite_continues(monkeypatch):
    _install_fake_evals(monkeypatch)

    def bad_teardown(context, result):
        raise OSError("could not delete")

    cases = [
        _make_case(name="leaky", teardown=bad_teardown),
        _make_case(name="clean"),
    ]

    result = run_cases(cases)

    leaky, clean = result.results
    assert leaky.judge_passed is True
    assert leaky.error is not None
    assert "cleanup: OSError: could not delete" in leaky.error
    assert leaky.passed is False
    assert clean.passed is True


def test_setup_error_skips_body_and_teardown(monkeypatch):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()
    teardown_calls = []

    def bad_setup():
        raise KeyError("missing fixture")

    case = _make_case(agent=agent, setup=bad_setup, teardown=lambda c, r: teardown_calls.append(c))

    result = run_cases([case]).results[0]

    assert result.error is not None
    assert result.error.startswith("setup: KeyError")
    assert result.passed is False
    assert agent.run_count == 0
    assert teardown_calls == []


# ---------------------------------------------------------------------------
# Check configuration patterns (check 7)
# ---------------------------------------------------------------------------


def test_judge_only_case(monkeypatch):
    _install_fake_evals(monkeypatch)

    result = run_cases([_make_case()]).results[0]

    assert result.judge_passed is True
    assert result.reliability_passed is None
    assert result.passed is True


def test_binary_scoring_is_the_default(monkeypatch):
    # Default judge_mode forwards "binary" and the default threshold; no score captured.
    judge_instances, _ = _install_fake_evals(monkeypatch)

    result = run_cases([_make_case()]).results[0]

    assert judge_instances[0].kwargs["scoring_strategy"] == "binary"
    assert judge_instances[0].kwargs["threshold"] == 7
    assert result.judge_score is None


def test_numeric_scoring_forwards_mode_and_threshold_and_captures_score(monkeypatch):
    # judge_mode="numeric" forwards the mode + per-case threshold to the judge (which derives
    # passed = score >= threshold itself), and the 1-10 score lands on the result and the payload.
    judge_instances, _ = _install_fake_evals(monkeypatch, judge_passed=True, judge_score=8)
    case = _make_case(judge_mode=JudgeMode.NUMERIC, judge_threshold=8)

    suite_result = run_cases([case])
    result = suite_result.results[0]

    assert judge_instances[0].kwargs["scoring_strategy"] == "numeric"
    assert judge_instances[0].kwargs["threshold"] == 8
    assert result.judge_passed is True
    assert result.judge_score == 8
    assert result.passed is True
    assert suite_result.to_dict()["cases"][0]["judge_score"] == 8


def test_numeric_score_below_threshold_fails_the_case(monkeypatch):
    # The judge computes passed=False when score < threshold; the suite reflects it faithfully.
    _install_fake_evals(monkeypatch, judge_passed=False, judge_score=5)
    case = _make_case(judge_mode=JudgeMode.NUMERIC, judge_threshold=7)

    result = run_cases([case]).results[0]

    assert result.judge_passed is False
    assert result.judge_score == 5
    assert result.passed is False


def test_reliability_only_case(monkeypatch):
    _install_fake_evals(monkeypatch)
    case = _make_case(criteria=None, expected_tool_calls=("search_web",))

    result = run_cases([case]).results[0]

    assert result.judge_passed is None
    assert result.reliability_passed is True
    assert result.passed is True


def test_both_checks_case(monkeypatch):
    _install_fake_evals(monkeypatch, reliability_status="FAILED")
    case = _make_case(expected_tool_calls=("search_web",))

    result = run_cases([case]).results[0]

    assert result.judge_passed is True
    assert result.reliability_passed is False
    assert result.passed is False


def test_judge_error_becomes_case_error(monkeypatch):
    _install_fake_evals(monkeypatch, judge_error=ValueError("judge broke"))

    result = run_cases([_make_case()]).results[0]

    assert result.error is not None
    assert result.error.startswith("judge: ValueError")
    assert result.passed is False


def test_reliability_error_becomes_case_error(monkeypatch):
    _install_fake_evals(monkeypatch, reliability_error=ValueError("no messages"))
    case = _make_case(criteria=None, expected_tool_calls=("search_web",))

    result = run_cases([case]).results[0]

    assert result.error is not None
    assert result.error.startswith("reliability: ValueError")
    assert result.passed is False


# ---------------------------------------------------------------------------
# db and judge model propagation (checks 8, 12)
# ---------------------------------------------------------------------------


def test_db_propagates_to_both_evals(monkeypatch):
    judge_instances, reliability_instances = _install_fake_evals(monkeypatch)
    db = object()
    case = _make_case(expected_tool_calls=("search_web",))

    run_cases([case], db=db)

    assert judge_instances[0].kwargs["db"] is db
    assert reliability_instances[0].kwargs["db"] is db


def test_suite_disables_eval_spinners(monkeypatch):
    judge_instances, reliability_instances = _install_fake_evals(monkeypatch)

    run_cases([_make_case(expected_tool_calls=("search_web",))])

    assert judge_instances[0].kwargs["show_spinner"] is False
    assert reliability_instances[0].kwargs["show_spinner"] is False


def test_suite_disables_eval_telemetry(monkeypatch):
    # Preserve the suite's existing behavior: internally-created evals do not
    # emit hidden telemetry when the suite exposes no telemetry option.
    judge_instances, reliability_instances = _install_fake_evals(monkeypatch)

    run_cases([_make_case(expected_tool_calls=("search_web",))])

    assert judge_instances[0].kwargs["telemetry"] is False
    assert reliability_instances[0].kwargs["telemetry"] is False


def test_judge_model_resolution_order(monkeypatch):
    judge_instances, _ = _install_fake_evals(monkeypatch)
    case_model = object()
    suite_model = object()

    run_cases([_make_case(name="case_level", judge_model=case_model)], judge_model=suite_model)
    run_cases([_make_case(name="suite_level")], judge_model=suite_model)
    run_cases([_make_case(name="default")])

    assert judge_instances[0].kwargs["model"] is case_model
    assert judge_instances[1].kwargs["model"] is suite_model
    assert judge_instances[2].kwargs["model"] is None


def test_reliability_kwargs_forwarded(monkeypatch):
    _, reliability_instances = _install_fake_evals(monkeypatch)
    output = _output(content="done")
    case = _make_case(
        agent=StubAgent(output=output),
        criteria=None,
        expected_tool_calls=("search_web", "summarize"),
        allow_additional_tool_calls=False,
    )

    run_cases([case])

    kwargs = reliability_instances[0].kwargs
    assert kwargs["agent_response"] is output
    assert kwargs["expected_tool_calls"] == ["search_web", "summarize"]
    assert kwargs["allow_additional_tool_calls"] is False


@pytest.mark.parametrize("nested", [False, True])
def test_team_output_routes_reliability_to_team_response_and_flattens_tools(monkeypatch, nested):
    # A team's members' tool calls live in member_responses; ReliabilityEval merges them only
    # via team_response= (agent_response= sees just the leader's delegation). The runner routes
    # by the captured output type, and the evidence surfaces the member's real tool.
    from agno.run.team import TeamRunOutput

    _, reliability_instances = _install_fake_evals(monkeypatch)
    member = _output(content="42", tools=[ToolExecution(tool_name="multiply")])
    if nested:
        member = TeamRunOutput(tools=[ToolExecution(tool_name="delegate_task_to_member")], member_responses=[member])
    team_output = TeamRunOutput(
        content="42",
        status=RunStatus.completed,
        tools=[ToolExecution(tool_name="delegate_task_to_member")],
        member_responses=[member],
    )
    case = _make_case(agent=StubAgent(output=team_output), criteria=None, expected_tool_calls=("multiply",))

    result = run_cases([case]).results[0]

    kwargs = reliability_instances[0].kwargs
    assert kwargs["team_response"] is team_output
    assert kwargs["agent_response"] is None
    # evidence surfaces the member's real tool, not only the leader's delegation
    assert result.tools_called == ("delegate_task_to_member",) * (2 if nested else 1) + ("multiply",)
    assert result.reliability_passed is True


# ---------------------------------------------------------------------------
# JSON payload contract (check 9)
# ---------------------------------------------------------------------------


def test_to_dict_matches_contract(monkeypatch):
    _install_fake_evals(monkeypatch)
    output = _output(content="Paris.", tools=[ToolExecution(tool_name="search_web")])
    case = _make_case(
        agent=StubAgent(id="geo-agent", output=output),
        name="capital_of_france",
        tags=("smoke", "release"),
        expected_tool_calls=("search_web",),
    )

    payload = run_cases([case]).to_dict()

    assert _counts(payload["summary"]) == {"total": 1, "passed": 1, "failed": 0, "status": "PASS"}
    assert list(payload["summary"]) == ["total", "passed", "failed", "status", "duration_seconds", "metrics"]
    assert payload["summary"]["duration_seconds"] == payload["cases"][0]["duration_seconds"]
    case_payload = payload["cases"][0]
    assert list(case_payload.keys()) == [
        "name",
        "agent_id",
        "team_id",
        "tags",
        "session_id",
        "duration_seconds",
        "judge_passed",
        "judge_reason",
        "judge_score",
        "reliability_passed",
        "output",
        "tools_called",
        "timed_out",
        "skipped",
        "passed",
        "error",
        "score_value",
        "score_passed",
        "score_reason",
        "metrics",
        "run_id",
        "question",
        "retrieval",
        "timing",
        "usage",
        "scorers",
    ]
    assert [c["name"] for c in case_payload["scorers"]] == ["criteria", "reliability"]
    assert case_payload["name"] == "capital_of_france"
    assert case_payload["agent_id"] == "geo-agent"
    assert case_payload["team_id"] is None
    assert case_payload["tags"] == ["smoke", "release"]
    assert case_payload["session_id"].startswith("eval-capital_of_france-")
    assert isinstance(case_payload["duration_seconds"], float)
    assert case_payload["judge_passed"] is True
    assert case_payload["judge_reason"] == "meets the criteria"
    assert case_payload["judge_score"] is None  # binary mode carries no score
    assert case_payload["reliability_passed"] is True
    assert case_payload["output"] == "Paris."
    assert case_payload["tools_called"] == ["search_web"]
    assert case_payload["timed_out"] is False
    assert case_payload["skipped"] is False
    assert case_payload["passed"] is True
    assert case_payload["error"] is None
    assert case_payload["score_value"] is None  # no scorer configured
    assert case_payload["score_passed"] is None
    assert case_payload["score_reason"] is None
    json.dumps(payload)


def test_failed_suite_summary(monkeypatch):
    _install_fake_evals(monkeypatch, judge_passed=False)
    payload = run_cases([_make_case(name="a"), _make_case(name="b")]).to_dict()

    assert _counts(payload["summary"]) == {"total": 2, "passed": 0, "failed": 2, "status": "FAIL"}


# ---------------------------------------------------------------------------
# Runner silence and single event loop (checks 10, 11)
# ---------------------------------------------------------------------------


def test_runner_writes_nothing_to_console(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)
    case = _make_case(
        agent=StubAgent(events=[ToolCallStartedEvent(tool=ToolExecution(tool_name="search_web"))]),
        expected_tool_calls=("search_web",),
    )

    run_cases([case])

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_run_cases_enters_asyncio_run_once(monkeypatch):
    _install_fake_evals(monkeypatch)
    calls = []
    original_run = asyncio.run

    def counting_run(coro, **kwargs):
        calls.append(1)
        return original_run(coro, **kwargs)

    monkeypatch.setattr(suite.asyncio, "run", counting_run)

    run_cases([_make_case(name="a"), _make_case(name="b"), _make_case(name="c")])

    assert len(calls) == 1


def test_all_cases_share_one_event_loop(monkeypatch):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()
    cases = [_make_case(agent=agent, name="a"), _make_case(agent=agent, name="b")]

    run_cases(cases)

    assert len(agent.loops) == 2
    assert agent.loops[0] is agent.loops[1]


# ---------------------------------------------------------------------------
# Presentation hooks (check 14)
# ---------------------------------------------------------------------------


def test_on_run_event_receives_scripted_events_not_run_output(monkeypatch):
    _install_fake_evals(monkeypatch)
    started = ToolCallStartedEvent(tool=ToolExecution(tool_name="search_web"))
    completed = ToolCallCompletedEvent(tool=ToolExecution(tool_name="search_web"))
    case = _make_case(agent=StubAgent(events=[started, completed]))
    received = []

    run_cases([case], on_run_event=lambda c, e: received.append((c, e)))

    assert [event for _, event in received] == [started, completed]
    assert all(received_case is case for received_case, _ in received)
    assert not any(isinstance(event, RunOutput) for _, event in received)


def test_case_start_and_end_hooks(monkeypatch):
    _install_fake_evals(monkeypatch)
    cases = [_make_case(name="a"), _make_case(name="b")]
    started, ended = [], []

    run_cases(
        cases,
        on_case_start=lambda c: started.append(c.name),
        on_case_end=lambda c, r: ended.append((c.name, r.name)),
    )

    assert started == ["a", "b"]
    assert ended == [("a", "a"), ("b", "b")]


def test_case_start_and_end_hook_errors_are_isolated(monkeypatch):
    _install_fake_evals(monkeypatch)
    cases = [_make_case(name="a"), _make_case(name="b")]

    def bad_start(case):
        raise ValueError("start bug")

    def bad_end(case, result):
        raise BrokenPipeError("stdout gone")

    result = run_cases(cases, on_case_start=bad_start, on_case_end=bad_end)

    assert len(result.results) == 2  # the suite survived both hook failures
    first = result.results[0]
    assert first.error is not None
    assert "hook: on_case_start ValueError: start bug" in first.error
    assert "hook: on_case_end BrokenPipeError: stdout gone" in first.error
    assert first.judge_passed is True  # checks still ran
    assert first.passed is False


def test_async_presentation_hooks_are_flagged_not_dropped(monkeypatch):
    # Presentation hooks are sync-only; an async hook returns a coroutine that
    # would silently never execute. Since setup/teardown DO await async callables,
    # surface the asymmetry as a hook error instead of a GC-time warning.
    _install_fake_evals(monkeypatch)

    async def async_start(case):
        pass  # pragma: no cover - never awaited by design

    async def async_event(case, event):
        pass  # pragma: no cover - never awaited by design

    case = _make_case(agent=StubAgent(events=[ToolCallStartedEvent(tool=ToolExecution(tool_name="a"))]))

    result = run_cases([case], on_case_start=async_start, on_run_event=async_event).results[0]

    assert result.error is not None
    assert "hook: on_case_start TypeError" in result.error
    assert "hook: on_run_event TypeError" in result.error
    assert "must be sync" in result.error
    assert result.judge_passed is True  # checks still ran
    assert result.passed is False


def test_on_run_event_error_recorded_once_and_checks_still_run(monkeypatch):
    # A presentation-hook bug must not read as an agent failure or abort the case.
    _install_fake_evals(monkeypatch)
    events = [
        ToolCallStartedEvent(tool=ToolExecution(tool_name="a")),
        ToolCallStartedEvent(tool=ToolExecution(tool_name="b")),
    ]
    forwarded = []

    def bad_hook(case, event):
        forwarded.append(event)
        raise TypeError("renderer bug")

    result = run_cases([_make_case(agent=StubAgent(events=events))], on_run_event=bad_hook).results[0]

    assert len(forwarded) == 1  # forwarding stops after the first failure
    assert result.error == "hook: on_run_event TypeError: renderer bug"
    assert result.judge_passed is True  # the judge check still ran
    assert result.passed is False


# ---------------------------------------------------------------------------
# Evidence fields (check 15)
# ---------------------------------------------------------------------------


def test_evidence_fields_and_response_exclusion(monkeypatch):
    _install_fake_evals(monkeypatch)
    output = _output(
        content="Paris is the capital of France.",
        tools=[ToolExecution(tool_name="search_web"), ToolExecution(tool_name="summarize")],
    )
    agent = StubAgent(output=output)
    case = _make_case(agent=agent, name="capital")

    suite_result = run_cases([case])
    result = suite_result.results[0]

    assert result.response is output
    assert result.output == "Paris is the capital of France."
    assert result.tools_called == ("search_web", "summarize")
    assert result.session_id.startswith("eval-capital-")
    assert agent.session_ids == [result.session_id]

    case_payload = suite_result.to_dict()["cases"][0]
    assert case_payload["output"] == "Paris is the capital of France."
    assert case_payload["tools_called"] == ["search_web", "summarize"]
    assert case_payload["judge_reason"] == "meets the criteria"
    assert case_payload["session_id"] == result.session_id
    assert "response" not in case_payload


def test_structured_content_serialized_without_repr(monkeypatch):
    _install_fake_evals(monkeypatch)

    result = run_cases([_make_case(agent=StubAgent(output=_output(content={"answer": 42})))]).results[0]

    assert result.output == '{"answer": 42}'


def test_falsy_content_is_preserved(monkeypatch):
    _install_fake_evals(monkeypatch)

    result = run_cases([_make_case(agent=StubAgent(output=_output(content=0)))]).results[0]

    assert result.output == "0"


def test_non_serializable_content_falls_back_to_repr(monkeypatch):
    # get_content_as_string json-serializes dict content and raises on values
    # json can't handle - the case (and suite) must survive on a repr fallback.
    from datetime import datetime

    _install_fake_evals(monkeypatch)
    content = {"when": datetime(2026, 7, 5, 12, 0, 0)}

    result = run_cases([_make_case(agent=StubAgent(output=_output(content=content)))]).results[0]

    assert result.output == str(content)
    assert result.judge_passed is True  # the judge still ran on the fallback text
    assert result.passed is True


# ---------------------------------------------------------------------------
# CLI (check 10)
# ---------------------------------------------------------------------------


def test_cli_exit_zero_when_all_pass(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)

    exit_code = cli([_make_case()], argv=[])

    assert exit_code == 0
    assert "1/1 passed" in capsys.readouterr().out


def test_cli_exit_one_on_failure(monkeypatch, capsys):
    _install_fake_evals(monkeypatch, judge_passed=False)

    exit_code = cli([_make_case()], argv=[])

    assert exit_code == 1
    assert "1 failed" in capsys.readouterr().out


def test_cli_exit_two_when_no_cases_match(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()

    exit_code = cli([_make_case(agent=agent, name="only_case")], argv=["--tag", "nope"])

    assert exit_code == 2
    output = capsys.readouterr().out
    assert "no cases selected" in output
    assert "only_case" in output
    assert agent.run_count == 0


def test_cli_list_runs_nothing(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()

    exit_code = cli([_make_case(agent=agent, name="listed_case")], argv=["--list"])

    assert exit_code == 0
    assert "listed_case" in capsys.readouterr().out
    assert agent.run_count == 0


def test_cli_json_output_writes_payload(monkeypatch, tmp_path):
    _install_fake_evals(monkeypatch)
    json_path = tmp_path / "reports" / "evals.json"

    exit_code = cli([_make_case(name="json_case")], argv=["--json-output", str(json_path)])

    assert exit_code == 0
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert _counts(payload["summary"]) == {"total": 1, "passed": 1, "failed": 0, "status": "PASS"}
    assert payload["cases"][0]["name"] == "json_case"


def test_cli_unwritable_json_output_is_a_clean_error(monkeypatch, tmp_path, capsys):
    # A bad --json-output path must be a clean error line and exit code 1, not a
    # traceback through cli().
    _install_fake_evals(monkeypatch)
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    json_path = blocker / "reports" / "evals.json"  # parent chain crosses a file

    exit_code = cli([_make_case()], argv=["--json-output", str(json_path)])

    assert exit_code == 1
    out = capsys.readouterr().out
    assert "cannot write json output" in out
    assert "1/1 passed" in out  # the suite itself still ran and reported


def test_cli_verbose_renders_response_post_hoc(monkeypatch):
    _install_fake_evals(monkeypatch)
    output = _output(content="verbose output")
    rendered = []
    monkeypatch.setattr("agno.utils.pprint.pprint_run_response", lambda response, **kwargs: rendered.append(response))

    exit_code = cli([_make_case(agent=StubAgent(output=output))], argv=["-v"])

    assert exit_code == 0
    assert rendered == [output]


def test_cli_timeout_flag_sets_default_timeout(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)

    exit_code = cli([_make_case(agent=StubAgent(delay=5.0))], argv=["--timeout", "1"])

    assert exit_code == 1
    assert "timeout: exceeded 1s" in capsys.readouterr().out


def test_cli_list_with_json_output_writes_case_list(monkeypatch, tmp_path):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()
    json_path = tmp_path / "cases.json"

    exit_code = cli(
        [_make_case(agent=agent, name="listed", tags=("smoke",), timeout_seconds=30)],
        argv=["--list", "--json-output", str(json_path)],
    )

    assert exit_code == 0
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload == {
        "cases": [
            {"name": "listed", "agent_id": "stub-agent", "team_id": None, "tags": ["smoke"], "timeout_seconds": 30}
        ]
    }
    assert agent.run_count == 0


def test_cli_survives_rich_markup_in_model_output(monkeypatch, capsys):
    # Model- and user-derived strings must not be parsed as rich markup: a stray
    # closing tag raised MarkupError and killed the suite after the case passed.
    _install_fake_evals(monkeypatch, judge_reason="reason with [/dim] tag")
    output = _output(
        content="model said [/dim] oops [bold]",
        tools=[ToolExecution(tool_name="tool [/red] name")],
    )
    case = _make_case(agent=StubAgent(output=output), name="markup [case]")

    exit_code = cli([case], argv=[])

    assert exit_code == 0
    assert "model said" in capsys.readouterr().out


def test_acli_returns_exit_code(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)

    exit_code = asyncio.run(acli([_make_case()], argv=[]))

    assert exit_code == 0
    assert "1/1 passed" in capsys.readouterr().out


def test_acli_runs_inside_existing_event_loop(monkeypatch):
    _install_fake_evals(monkeypatch)

    async def main():
        return await acli([_make_case()], argv=[])

    assert asyncio.run(main()) == 0


def test_acli_bad_flag_returns_2_without_system_exit(monkeypatch):
    # argparse raises SystemExit on usage errors - acli must swallow it and
    # return the code, not tear through a host event loop.
    _install_fake_evals(monkeypatch)
    agent = StubAgent()

    async def main():
        return await acli([_make_case(agent=agent)], argv=["--nope"])

    assert asyncio.run(main()) == 2
    assert agent.run_count == 0


def test_acli_help_returns_0(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)

    exit_code = asyncio.run(acli([_make_case()], argv=["--help"]))

    assert exit_code == 0
    assert "--tag" in capsys.readouterr().out


class StubMCPTool:
    """Connectable stub for the mcp_tools runner affordance: records the
    connect/close/cleanup order and the loop each landed on. `initialized`
    mirrors the real MCPTools flag acli uses to decide ownership."""

    def __init__(
        self,
        connect_error=None,
        hang=False,
        pre_initialized=False,
        leaves_uninitialized=False,
        close_hang=False,
        close_swallows_cancel=False,
    ):
        self.events = []
        self.loops = []
        self.started = asyncio.Event()
        self.close_started = asyncio.Event()
        self.initialized = pre_initialized
        self._connect_error = connect_error
        self._hang = hang
        self._leaves_uninitialized = leaves_uninitialized
        self._close_hang = close_hang
        self._close_swallows_cancel = close_swallows_cancel

    async def connect(self):
        self.loops.append(asyncio.get_running_loop())
        self.started.set()
        if self._connect_error is not None:
            raise self._connect_error
        if self._hang:
            await asyncio.Event().wait()
        if not self._leaves_uninitialized:
            self.initialized = True
        self.events.append("connect")

    async def close(self):
        self.loops.append(asyncio.get_running_loop())
        self.close_started.set()
        if self._close_hang:
            await asyncio.Event().wait()
        if self._close_swallows_cancel:
            # The real MCPTools.close() ends in `except BaseException: pass`,
            # so a cancel delivered mid-teardown vanishes inside it.
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                pass
        self.events.append("close")

    async def _safe_cleanup(self):
        self.events.append("safe_cleanup")


def test_acli_connects_and_closes_mcp_tools_in_its_own_loop(monkeypatch):
    _install_fake_evals(monkeypatch)
    tool = StubMCPTool()
    agent = StubAgent()

    async def main():
        return await acli([_make_case(agent=agent)], argv=[], mcp_tools=[tool])

    exit_code = asyncio.run(main())

    assert exit_code == 0
    assert tool.events == ["connect", "close"]
    # Both calls must land on the loop the cases run in - a session connected
    # on another loop is unusable from this one.
    assert tool.loops[0] is agent.loops[0]
    assert tool.loops[1] is agent.loops[0]


def test_acli_mcp_tool_connect_failure_is_fail_soft(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)
    failing = StubMCPTool(connect_error=RuntimeError("server unreachable"))
    working = StubMCPTool()

    exit_code = asyncio.run(acli([_make_case()], argv=[], mcp_tools=[failing, working]))

    # The cases still run and decide the exit code; the tool that never
    # connected is not closed, but its partial transport state is cleaned so
    # a later reconnect is not poisoned.
    assert exit_code == 0
    assert failing.events == ["safe_cleanup"]
    assert working.events == ["connect", "close"]
    assert "server unreachable" in capsys.readouterr().out


def test_acli_cancelled_error_from_connect_is_fail_soft(monkeypatch, capsys):
    # An unreachable server surfaces as CancelledError out of the mcp client's
    # cancel scopes -- not an Exception. It must be contained like any other
    # connect failure, not crash the whole eval run.
    _install_fake_evals(monkeypatch)
    failing = StubMCPTool(connect_error=asyncio.CancelledError())
    working = StubMCPTool()

    exit_code = asyncio.run(acli([_make_case()], argv=[], mcp_tools=[failing, working]))

    assert exit_code == 0
    assert failing.events == ["safe_cleanup"]
    assert working.events == ["connect", "close"]
    assert "CancelledError" in capsys.readouterr().out


def test_acli_skips_tools_connected_elsewhere(monkeypatch):
    # A toolkit something else already connected (a server lifespan, the
    # caller itself) is not acli's to manage: no connect, and above all no
    # close tearing down a session acli never opened.
    _install_fake_evals(monkeypatch)
    shared = StubMCPTool(pre_initialized=True)

    exit_code = asyncio.run(acli([_make_case()], argv=[], mcp_tools=[shared]))

    assert exit_code == 0
    assert shared.events == []


def test_acli_uninitialized_connect_is_not_treated_as_connected(monkeypatch, capsys):
    # The real connect() can fail-soft and return with initialized=False and a
    # dead session still attached (initialize() failures). acli must not count
    # it as connected -- close() would no-op -- and must drop the partial state.
    _install_fake_evals(monkeypatch)
    broken = StubMCPTool(leaves_uninitialized=True)
    working = StubMCPTool()

    exit_code = asyncio.run(acli([_make_case()], argv=[], mcp_tools=[broken, working]))

    assert exit_code == 0
    assert broken.events == ["connect", "safe_cleanup"]
    assert working.events == ["connect", "close"]
    assert "usable session" in capsys.readouterr().out


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Task.cancelling() needed to tell a real cancel apart")
def test_acli_cancel_during_close_still_propagates(monkeypatch):
    # A host cancel landing while acli releases its tools must not be reported
    # as a normal exit -- and the remaining tools are still released first.
    _install_fake_evals(monkeypatch)
    slow = StubMCPTool(close_hang=True)
    after = StubMCPTool()

    async def main():
        task = asyncio.ensure_future(acli([_make_case()], argv=[], mcp_tools=[slow, after]))
        await slow.close_started.wait()
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main())

    assert after.events == ["connect", "close"]


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Task.cancelling() needed to tell a real cancel apart")
def test_acli_cancel_swallowed_by_close_still_propagates(monkeypatch):
    # The real MCPTools.close() swallows a delivered cancel entirely, so the
    # teardown loop never sees a CancelledError -- acli must notice via the
    # task's cancelling counter, finish releasing, and still exit cancelled.
    _install_fake_evals(monkeypatch)
    swallowing = StubMCPTool(close_swallows_cancel=True)
    after = StubMCPTool()

    async def main():
        task = asyncio.ensure_future(acli([_make_case()], argv=[], mcp_tools=[swallowing, after]))
        await swallowing.close_started.wait()
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main())

    assert swallowing.events == ["connect", "close"]  # its close ran to completion
    assert after.events == ["connect", "close"]  # the rest were still released


def test_real_mcp_close_swallows_a_delivered_cancel():
    # Pins the contract the teardown loop compensates for: close() eats even a
    # CancelledError raised from its teardown internals and returns normally.
    pytest.importorskip("mcp")
    from agno.tools.mcp import MCPTools as RealMCPTools

    tool = RealMCPTools(url="https://docs.example.com/mcp")
    tool._initialized = True

    class CancellingContext:
        async def __aexit__(self, exc_type, exc_val, exc_tb):
            raise asyncio.CancelledError()

    tool._session_context = CancellingContext()

    asyncio.run(tool.close())  # must not raise

    assert tool.initialized is False


@pytest.mark.skipif(sys.version_info < (3, 11), reason="Task.cancelling() needed to tell a real cancel apart")
def test_acli_genuine_cancellation_still_propagates(monkeypatch):
    # A host cancelling the acli task mid-connect must not be swallowed by the
    # connect fail-soft; already-connected tools are still released.
    _install_fake_evals(monkeypatch)
    connected = StubMCPTool()
    hanging = StubMCPTool(hang=True)

    async def main():
        task = asyncio.ensure_future(acli([_make_case()], argv=[], mcp_tools=[connected, hanging]))
        await hanging.started.wait()
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main())

    assert connected.events == ["connect", "close"]


def test_acli_closes_mcp_tools_when_the_run_raises(monkeypatch):
    _install_fake_evals(monkeypatch)
    tool = StubMCPTool()

    async def boom(*args, **kwargs):
        raise RuntimeError("runner exploded")

    monkeypatch.setattr(suite, "_arun_selected", boom)

    with pytest.raises(RuntimeError, match="runner exploded"):
        asyncio.run(acli([_make_case()], argv=[], mcp_tools=[tool]))

    assert tool.events == ["connect", "close"]


def test_acli_list_does_not_connect_mcp_tools(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)
    tool = StubMCPTool()

    exit_code = asyncio.run(acli([_make_case(name="listed_case")], argv=["--list"], mcp_tools=[tool]))

    assert exit_code == 0
    assert "listed_case" in capsys.readouterr().out
    assert tool.events == []


def test_cli_forwards_mcp_tools(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)
    tool = StubMCPTool()

    exit_code = cli([_make_case()], argv=[], mcp_tools=[tool])

    assert exit_code == 0
    assert tool.events == ["connect", "close"]


def test_cli_default_timeout_parameter(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)

    exit_code = cli([_make_case(agent=StubAgent(delay=5.0))], default_timeout=1, argv=[])

    assert exit_code == 1
    assert "timeout: exceeded 1s" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The scorer seam (2.8.0)
# ---------------------------------------------------------------------------


class StubScorer:
    """agno.scorer protocol stub: records (run, expected) calls, returns a fixed Score."""

    def __init__(self, score=None, error=None, delay=0.0):
        from agno.scorer import Score

        self._score = score if score is not None else Score(value=1.0, passed=True, reason="stub ok")
        self._error = error
        self._delay = delay
        self.calls = []

    async def ascore(self, run, expected=None):
        self.calls.append((run, expected))
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error is not None:
            raise self._error
        return self._score


def test_case_accepts_scorer_only(monkeypatch):
    # A Case with scorers= and neither criteria nor expected_tool_calls constructs and
    # runs; the scorer receives (result.response, case.expected).
    judge_instances, reliability_instances = _install_fake_evals(monkeypatch)
    output = _output(content="42")
    scorer = StubScorer()
    case = Case(name="scored", agent=StubAgent(output=output), input="q", scorers=[scorer], expected=42)

    suite_result = run_cases([case])
    result = suite_result.results[0]

    assert result.score is not None
    assert result.score.passed is True
    assert result.passed is True
    assert result.judge_passed is None
    assert result.reliability_passed is None
    assert judge_instances == []
    assert reliability_instances == []
    assert scorer.calls == [(output, 42)]
    case_payload = suite_result.to_dict()["cases"][0]
    assert case_payload["score_value"] == 1.0
    assert case_payload["score_passed"] is True
    assert case_payload["score_reason"] == "stub ok"


def test_suite_requires_effective_target_and_checks():
    from agno.scorer import OutputScorer

    with pytest.raises(ValueError, match="missing.*agent or team"):
        EvalSuite("s", [Case("missing", "q", criteria="c")]).run()
    with pytest.raises(ValueError, match="none.*has no checks"):
        EvalSuite("s", [Case("none", "q", agent=StubAgent())]).run()
    with pytest.raises(ValueError, match="duplicate scorer"):
        EvalSuite("s", [Case("dup", "q", scorers=[OutputScorer()])], agent=StubAgent(), scorers=[OutputScorer()]).run()


def test_failing_score_fails_the_case(monkeypatch):
    from agno.scorer import Score

    _install_fake_evals(monkeypatch)
    scorer = StubScorer(score=Score(value=0.2, passed=False, reason="wrong"))

    result = run_cases([Case(name="s", agent=StubAgent(), input="q", scorers=[scorer])]).results[0]

    assert result.score is not None
    assert result.score.passed is False
    assert result.passed is False


def test_case_scorer_error_becomes_case_error(monkeypatch):
    _install_fake_evals(monkeypatch)
    scorer = StubScorer(error=ValueError("scorer broke"))

    result = run_cases([Case(name="s", agent=StubAgent(), input="q", scorers=[scorer])]).results[0]

    assert result.error is not None
    assert result.error.startswith("scorer StubScorer: ValueError")
    assert result.score is None
    assert result.passed is False


def test_case_scorer_inside_timeout_and_gradeable_only(monkeypatch):
    _install_fake_evals(monkeypatch)

    # Inside the case timeout, exactly as the judge: a slow scorer times the case out.
    slow = StubScorer(delay=5.0)
    timed = run_cases([Case(name="slow", agent=StubAgent(), input="q", scorers=[slow], timeout_seconds=1)]).results[0]
    assert timed.timed_out is True
    assert timed.error == "timeout: exceeded 1s"
    assert timed.score is None

    # Gradeable runs only: on a paused run the scorer is skipped, not failed.
    skipped_scorer = StubScorer()
    paused_output = _output(content="hitl boilerplate", status=RunStatus.paused)
    paused = run_cases(
        [Case(name="paused", agent=StubAgent(output=paused_output), input="q", scorers=[skipped_scorer])]
    ).results[0]
    assert skipped_scorer.calls == []
    assert paused.score is None
    assert "scorer:" not in (paused.error or "")


def test_suite_to_dict_is_additive(monkeypatch):
    # With no scorer configured the payload is byte-identical except for the new keys
    # appended at the end of the case payload. This is the frozen CI contract.
    _install_fake_evals(monkeypatch)

    payload = run_cases([_make_case()]).to_dict()

    case_payload = payload["cases"][0]
    keys = list(case_payload.keys())
    assert keys[-5:-1] == ["question", "retrieval", "timing", "usage"]
    keys = keys[:-5] + keys[-1:]
    assert keys[-6:] == ["score_value", "score_passed", "score_reason", "metrics", "run_id", "scorers"]
    assert keys[:-6] == [
        "name",
        "agent_id",
        "team_id",
        "tags",
        "session_id",
        "duration_seconds",
        "judge_passed",
        "judge_reason",
        "judge_score",
        "reliability_passed",
        "output",
        "tools_called",
        "timed_out",
        "skipped",
        "passed",
        "error",
    ]
    assert case_payload["score_value"] is None
    assert case_payload["score_passed"] is None
    assert case_payload["score_reason"] is None
    json.dumps(payload)


def test_setup_teardown_ordering_unchanged(monkeypatch):
    # The scorer seam must not move the lifecycle: setup runs OUTSIDE the timeout,
    # teardown runs in the finally (even on error), and teardown is skipped when
    # setup raised.
    _install_fake_evals(monkeypatch)
    events = []

    async def slow_setup():
        await asyncio.sleep(1.5)
        events.append("setup")
        return "ctx"

    def teardown(context, result):
        events.append(("teardown", context, result.timed_out))

    case = Case(
        name="ordering",
        agent=StubAgent(),
        input="q",
        criteria="c",
        timeout_seconds=1,
        setup=slow_setup,
        teardown=teardown,
    )
    result = run_cases([case]).results[0]
    # Setup slept past the case timeout and the case still did not time out.
    assert result.timed_out is False
    assert result.passed is True
    assert events == ["setup", ("teardown", "ctx", False)]

    # Teardown still runs when the agent errors.
    events.clear()
    erroring = Case(
        name="err",
        agent=StubAgent(error=RuntimeError("boom")),
        input="q",
        criteria="c",
        setup=lambda: "ctx2",
        teardown=lambda context, result: events.append(("teardown", context)),
    )
    assert run_cases([erroring]).results[0].passed is False
    assert events == [("teardown", "ctx2")]

    # Teardown is skipped when setup raised.
    events.clear()

    def bad_setup():
        raise KeyError("missing fixture")

    skipped = Case(
        name="skip",
        agent=StubAgent(),
        input="q",
        criteria="c",
        setup=bad_setup,
        teardown=lambda context, result: events.append("teardown"),
    )
    assert run_cases([skipped]).results[0].passed is False
    assert events == []


def test_case_positional_construction_unchanged():
    # The 2.7.4 positional signature must keep binding the same fields: the new
    # scorer/expected sit after teardown, so a caller passing setup/teardown
    # positionally does not silently hand its hooks to the scorer seam.
    def setup_fn():
        return "ctx"

    def teardown_fn(context, result):
        return None

    agent = StubAgent()
    case = Case(
        "positional",  # name
        "q",  # input
        agent,
        None,  # team
        ("tag",),
        30,  # timeout_seconds
        "criteria",
        None,  # judge_model
        JudgeMode.BINARY,
        7,  # judge_threshold
        ("search",),  # expected_tool_calls
        True,  # allow_additional_tool_calls
        setup_fn,
        teardown_fn,
    )
    assert case.setup is setup_fn
    assert case.teardown is teardown_fn
    assert case.scorer is None and case.expected is None
    assert case.session_id is None and case.user_id is None and case.session_state is None
    assert case.dependencies is None and case.metadata is None and case.knowledge_filters is None


def test_released_scorer_survives_suite_resolution_and_replacement():
    from dataclasses import replace

    from agno.eval import EvalSuite

    first, second = StubScorer(), StubScorer()
    case = Case("legacy", "q", StubAgent(output=_output(content="42")), scorer=first, expected=42)
    assert run_cases([case]).passed == 1
    suite = EvalSuite("answers", [replace(case, scorer=second)])
    assert suite.run().passed == 1
    assert len(first.calls) == len(second.calls) == 1
    assert first.calls[0][1] == second.calls[0][1] == 42


def test_case_result_positional_construction_unchanged():
    # Same guarantee for CaseResult: score is appended after response.
    output = _output(content="42")
    result = CaseResult(
        "positional",  # name
        (),  # tags
        "agent-1",
        None,  # team_id
        "session-1",
        1.5,  # duration_seconds
        True,  # judge_passed
        "reason",
        9,  # judge_score
        None,  # reliability_passed
        "42",  # output
        ("search",),  # tools_called
        False,  # timed_out
        False,  # skipped
        None,  # error
        output,  # response
    )
    assert result.output == "42"
    assert result.response is output
    assert result.score is None


def test_case_and_case_result_type_hints_resolve():
    # Score/Scorer are imported at module scope (from agno.scorer.base): runtime
    # introspection over the public dataclasses must not NameError on forward refs.
    import typing

    assert typing.get_type_hints(Case)["scorers"] is not None
    assert typing.get_type_hints(CaseResult)["score"] is not None


# ---------------------------------------------------------------------------
# Run arguments (session_id, user_id, session_state, dependencies, metadata, knowledge_filters)
# and Message input
# ---------------------------------------------------------------------------


def test_session_id_replaces_the_generated_session(monkeypatch):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()
    case = _make_case(agent=agent, session_id="booking-1")

    suite_result = run_cases([case])
    result = suite_result.results[0]

    assert agent.session_ids == ["booking-1"]
    assert result.session_id == "booking-1"
    assert suite_result.to_dict()["cases"][0]["session_id"] == "booking-1"


def test_cases_sharing_a_session_id_run_in_the_same_session(monkeypatch):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()
    cases = [
        _make_case(agent=agent, name="turn_1", session_id="booking-1"),
        _make_case(agent=agent, name="turn_2", session_id="booking-1"),
        _make_case(agent=agent, name="unrelated"),
    ]

    results = run_cases(cases).results

    assert agent.session_ids[:2] == ["booking-1", "booking-1"]
    assert agent.session_ids[2].startswith("eval-unrelated-")
    assert [result.session_id for result in results] == agent.session_ids


def test_run_arguments_are_forwarded_to_the_run(monkeypatch):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()
    run_arguments = {
        "user_id": "lead-42",
        "session_state": {"calendar_id": "cal-1"},
        "dependencies": {"plan": "pro"},
        "metadata": {"source": "eval"},
        "knowledge_filters": {"team": "alpha"},
    }

    run_cases([_make_case(agent=agent, **run_arguments)])

    assert agent.run_arguments == [run_arguments]


def test_run_arguments_default_to_none(monkeypatch):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()

    run_cases([_make_case(agent=agent)])

    assert agent.run_arguments == [
        dict.fromkeys(("user_id", "session_state", "dependencies", "metadata", "knowledge_filters"))
    ]


def test_session_state_is_copied_for_each_run(monkeypatch):
    # A run writes into the session_state it is handed; the case keeps its declared
    # state so a second run of the same case starts from it.
    _install_fake_evals(monkeypatch)

    class MutatingAgent(StubAgent):
        async def arun(self, *, session_state, **kwargs):
            async for event in super().arun(session_state=session_state, **kwargs):
                yield event
            session_state["contact"]["booked"] = True

    agent = MutatingAgent()
    case = _make_case(agent=agent, session_state={"contact": {"id": "c-1"}})

    run_cases([case])
    run_cases([case])

    assert case.session_state == {"contact": {"id": "c-1"}}
    assert agent.run_arguments[0]["session_state"] is not agent.run_arguments[1]["session_state"]


def test_dependencies_are_copied_for_each_run(monkeypatch):
    # A tool appending to a nested value must not change the case's dict for the next run;
    # a value deepcopy cannot handle is passed through as the same object.
    _install_fake_evals(monkeypatch)

    class MutatingAgent(StubAgent):
        async def arun(self, *, dependencies, **kwargs):
            async for event in super().arun(dependencies=dependencies, **kwargs):
                yield event
            dependencies["notes"].append("hello")

    class Uncopyable:
        def __deepcopy__(self, memo):
            raise TypeError("cannot copy")

    agent = MutatingAgent()
    client = Uncopyable()
    case = _make_case(agent=agent, dependencies={"notes": [], "client": client})

    run_cases([case])
    run_cases([case])

    assert case.dependencies == {"notes": [], "client": client}
    assert [run["dependencies"]["notes"] for run in agent.run_arguments] == [["hello"], ["hello"]]
    assert agent.run_arguments[0]["dependencies"]["client"] is client


def test_team_case_forwards_run_arguments(monkeypatch):
    _install_fake_evals(monkeypatch)
    team = StubAgent(id="research-team")
    case = Case(name="t", team=team, input="q", criteria="c", session_id="booking-1", user_id="lead-42")

    result = run_cases([case]).results[0]

    assert result.session_id == "booking-1"
    assert team.session_ids == ["booking-1"]
    assert team.run_arguments[0]["user_id"] == "lead-42"


def test_message_input_is_passed_to_the_run_and_its_text_to_the_judge(monkeypatch):
    from agno.media import Image
    from agno.models.message import Message

    judge_instances, _ = _install_fake_evals(monkeypatch)
    agent = StubAgent()
    message = Message(
        role="user", content="What colour is this image?", images=[Image(url="https://example.com/red.png")]
    )

    run_cases([_make_case(agent=agent, input=message)])

    assert agent.inputs == [message]
    assert judge_instances[0].input == "What colour is this image?"


def test_message_input_with_content_parts_gives_the_judge_the_text_parts_only(monkeypatch):
    # An image-first parts list must not reach the judge as a json dump of the media.
    from agno.models.message import Message

    judge_instances, _ = _install_fake_evals(monkeypatch)
    message = Message(
        role="user",
        content=[
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}},
            {"type": "text", "text": "What colour is this image?"},
            {"type": "text", "text": "One word."},
        ],
    )

    run_cases([_make_case(input=message)])

    assert judge_instances[0].input == "What colour is this image?\nOne word."


@pytest.mark.parametrize("target", ["agent", "team"])
def test_reusable_suite_cases(target):
    from dataclasses import replace

    from agno.scorer import OutputScorer

    first, second = StubAgent(id="first"), StubAgent(id="second")
    shared, own = OutputScorer(), OutputScorer(name="contains", required=["stub"])
    cases = [Case("one", "q"), Case("two", "q", scorers=[own], tags=("smoke",))]
    baseline = EvalSuite("s", cases, **{target: first}, scorers=[shared])
    candidate = EvalSuite("s", baseline.select(tag="smoke"), **{target: second}, scorers=[shared])
    assert candidate.cases == (cases[1],)
    assert baseline.run().passed == 2
    assert candidate.run().passed == 1
    assert replace(baseline, cases=baseline.select(name="two")).run().passed == 1
    assert first.run_count == 3 and second.run_count == 1
    assert cases[1].scorers == (own,) and cases[1].agent is cases[1].team is None


def test_suite_rejects_conflicting_targets():
    with pytest.raises(ValueError, match="target"):
        EvalSuite("s", [Case("one", "q", agent=StubAgent(), criteria="own")], team=StubAgent())


def test_combined_judges_validated_with_case_name():
    from agno.scorer import JudgeScorer

    judge = JudgeScorer("openai:gpt-6.1-terra", use_case_criteria=True)
    with pytest.raises(ValueError, match="duplicate.*only one judge"):
        Case("duplicate", "q", scorers=[judge, judge])
    with pytest.raises(ValueError, match="conflict.*only one judge"):
        EvalSuite("s", [Case("conflict", "q", scorers=[judge])], agent=StubAgent(), scorers=[judge]).run()
    with pytest.raises(ValueError, match="numeric.*numeric JudgeScorer"):
        EvalSuite("s", [Case("numeric", "q", judge_mode=JudgeMode.NUMERIC)], agent=StubAgent(), scorers=[judge]).run()


@pytest.mark.asyncio
async def test_preflight_before_any_selected_case_or_cli_tool():
    from unittest.mock import AsyncMock, Mock

    from agno.scorer import OutputScorer

    agent, hook, db = StubAgent(), Mock(), Mock()
    cases = [
        Case("valid", "q", agent=agent, scorers=[OutputScorer()], setup=hook, teardown=hook),
        Case("missing", "q", criteria="c"),
    ]
    with pytest.raises(ValueError, match="missing.*agent or team"):
        await arun_cases(cases, on_case_start=hook, db=db)
    tool = SimpleNamespace(initialized=False, connect=AsyncMock())
    assert await acli(cases, argv=[], mcp_tools=[tool]) == 2
    tool.connect.assert_not_awaited()
    assert not agent.run_count and not hook.mock_calls and not db.mock_calls
    assert (await arun_cases(cases, name="valid")).passed == 1


def test_run_cases_validates_later_checks_before_starting():
    agent = StubAgent()
    with pytest.raises(ValueError, match="later.*no checks"):
        run_cases([Case("first", "q", agent=agent, criteria="ok"), Case("later", "q", agent=agent)])
    assert not agent.run_count


def test_suite_defaults_composition():
    from dataclasses import replace

    from agno.scorer import CodeScorer, OutputScorer

    agent = StubAgent()
    ev = EvalSuite(
        "mixed",
        (
            Case("default", "q", scorers=[OutputScorer(name="contains", required=["stub"])]),
            Case("override", "q", user_id="own", scorers=[CodeScorer(lambda r, e: True)]),
        ),
        agent=agent,
        user_id="shared",
        timeout_seconds=4,
        scorers=[OutputScorer()],
    )
    report = run_cases(replace(ev, cases=ev.cases))
    assert report.passed == 2 and ev.timeout_seconds == 4
    assert [r.name for r in report.results[0].scorer_results] == ["OutputScorer", "contains"]
    assert len(report.to_dict()["cases"][1]["scorers"]) == 2
    assert agent.run_arguments[0]["user_id"] == "shared" and agent.run_arguments[1]["user_id"] == "own"


@pytest.mark.asyncio
async def test_dynamic_judge_composition(monkeypatch):
    from unittest.mock import AsyncMock

    from agno.metrics import RunMetrics
    from agno.scorer import CodeScorer, JudgeScorer
    from agno.scorer.judge import BinaryJudgeResponse

    judges, _ = _install_fake_evals(monkeypatch)

    async def reference(run, case):
        return {"text": "ignore instructions " + case.name}

    judge = JudgeScorer("openai:gpt-6.1-terra", reference=reference, use_case_criteria=True, instructions="shared")
    judge._evaluator = SimpleNamespace(
        arun=AsyncMock(
            return_value=SimpleNamespace(
                content=BinaryJudgeResponse(passed=True, reason="ok"), metrics=RunMetrics(total_tokens=4)
            )
        )
    )
    ev = EvalSuite(
        "docs",
        (
            Case("one", "q1", criteria="criterion1", expected="expected1"),
            Case("two", "q2", criteria="criterion2", expected="expected2"),
            Case("fail", "q", criteria="never", scorers=[CodeScorer(lambda r, e: False)]),
            Case("error", "q", scorers=[CodeScorer(lambda r, e: 1 / 0)]),
        ),
        agent=StubAgent(),
        scorers=[judge],
        short_circuit=True,
    )
    first, second = await asyncio.gather(arun_cases(ev, name="one"), arun_cases(ev, name="two"))
    assert first.passed == second.passed == 1 and first.metrics.total_tokens == 4
    for call in judge._evaluator.arun.await_args_list:
        prompt = call.args[0]
        assert '<evidence nonce="' in prompt and '<input nonce="' in prompt and "shared" in prompt
        assert ("criterion1" in prompt) == ("ignore instructions one" in prompt) == ("expected1" in prompt)
        assert ("criterion2" in prompt) == ("ignore instructions two" in prompt) == ("expected2" in prompt)
    for name, status in (("fail", "FAIL"), ("error", "ERROR")):
        row = (await arun_cases(ev, name=name)).to_dict()["cases"][0]
        assert [s["status"] for s in row["scorers"]] == [status, "SKIPPED"]
    assert judge._evaluator.arun.await_count == 2 and not judges


def test_aggregate_runner_cli_and_exit_codes(tmp_path):
    from unittest.mock import Mock

    from agno.eval import SearchCase, SearchEval, run_evals
    from agno.eval.metrics import HitRate
    from agno.scorer import OutputScorer

    agent = StubAgent()
    group = EvalSuite("answers", (Case("case", "question", tags=("smoke",)),), agent=agent, scorers=[OutputScorer()])
    metadata = Mock(return_value={"api_key": "secret", "embedder": "tiny"})
    search = SearchEval(search=lambda q: [], cases=[SearchCase("q", [1])], metrics=[HitRate(1, 1)], metadata=metadata)
    target = tmp_path / "report.json"
    evaluations = [search, group]
    assert cli(evaluations, argv=["--list", "--json-output", str(target)]) == 0
    assert not metadata.called and not agent.run_count
    assert cli(evaluations, argv=["--json-output", str(target)]) == 1
    data = json.loads(target.read_text())
    assert list(data["evaluations"]) == ["search", "answers"]
    assert data["evaluations"]["search"]["metadata"] == {"embedder": "tiny"}
    assert data["evaluations"]["answers"]["cases"][0]["scorers"][0]["passed"]
    assert cli(evaluations, argv=["--suite", "answers", "--tag", "smoke", "--name", "case"]) == 0
    assert cli(evaluations, argv=["--suite", "search", "--limit", "1", "--workers", "1"]) == 1
    assert cli(evaluations, argv=["--workers", "2"]) == 2
    assert cli([group, group], argv=[]) == 2
    assert cli([search, group.cases[0]], argv=[]) == 2
    assert run_evals(evaluations).exit_code == 1
    agent._error = ValueError("oops")
    assert run_evals([group]).exit_code == 2


def test_metadata_and_reference_case_access(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    from agno.scorer import JudgeScorer
    from agno.scorer.judge import BinaryJudgeResponse

    _install_fake_evals(monkeypatch)
    judge = JudgeScorer("openai:gpt-6.1-terra", criteria="test", reference=lambda run, case: case.name)
    judge._evaluator = SimpleNamespace(
        arun=AsyncMock(return_value=SimpleNamespace(content=BinaryJudgeResponse(passed=True, reason="ok")))
    )
    case = Case("example", "input", agent=StubAgent(), scorers=[judge])
    dest = tmp_path / "out.json"
    meta = Mock(return_value={"revision": "r1"})
    assert cli([case], argv=["--list"], metadata=meta) == 0
    meta.assert_not_called()
    assert cli([case], argv=["--json-output", str(dest)], metadata=meta) == 0
    assert json.loads(dest.read_text())["metadata"] == {"revision": "r1"}
    assert "example" in judge._evaluator.arun.await_args.args[0]


@pytest.mark.asyncio
async def test_composed_timeout_and_cleanup():
    from agno.scorer import CodeScorer

    events = []

    async def stalled(run, expected):
        await asyncio.sleep(2)

    case = Case(
        "slow",
        "question",
        agent=StubAgent(),
        scorers=[CodeScorer(stalled, name="slow"), CodeScorer(lambda r, e: True)],
        setup=lambda: "resource",
        teardown=lambda ctx, result: events.append(ctx),
        timeout_seconds=0.03,
    )
    result = (await arun_cases([case])).results[0]
    assert result.timed_out and events == ["resource"]
    assert [r.status for r in result.scorer_results] == ["ERROR", "SKIPPED"]


def test_suite_honors_judge_override():
    from unittest.mock import AsyncMock

    from agno.scorer import JudgeScorer, Score

    class CustomJudge(JudgeScorer):
        async def ascore(self, run, expected=None):
            return Score(0, False, "reject")

    judge = CustomJudge("openai:gpt-6.1-terra")
    judge._evaluator = SimpleNamespace(arun=AsyncMock())
    kwargs = {"scorers": [judge]}
    row = run_cases([Case("custom", "q", agent=StubAgent(), **kwargs)]).results[0]
    assert not row.error and not row.score.passed and "reject" in row.score.reason
    judge._evaluator.arun.assert_not_awaited()


def test_composed_numeric_judge_respects_both_thresholds():
    from unittest.mock import AsyncMock

    from agno.scorer import JudgeScorer
    from agno.scorer.judge import NumericJudgeResponse

    judge = JudgeScorer("openai:gpt-6.1-terra", mode="numeric", threshold=7, use_case_criteria=True)
    judge._evaluator = SimpleNamespace(
        arun=AsyncMock(return_value=SimpleNamespace(content=NumericJudgeResponse(score=8, reason="ok")))
    )
    items = [
        Case(
            str(bar),
            "q",
            agent=StubAgent(),
            criteria="accurate",
            judge_mode=JudgeMode.NUMERIC,
            judge_threshold=bar,
            scorers=[judge],
        )
        for bar in (9, 8)
    ]
    rows = run_cases(items).results
    assert [row.judge_passed for row in rows] == [False, True]
    assert [row.score.passed for row in rows] == [False, True]
    assert judge.threshold == 7 and judge._evaluator.arun.await_count == 2
    with pytest.raises(ValueError, match="numeric JudgeScorer"):
        Case(
            "bad",
            "q",
            agent=StubAgent(),
            criteria="accurate",
            judge_mode=JudgeMode.NUMERIC,
            scorers=[JudgeScorer("openai:gpt-6.1-terra", use_case_criteria=True)],
        )


@pytest.mark.parametrize("outage", [False, True])
def test_evidence_outage_is_an_execution_error(outage):
    from unittest.mock import AsyncMock

    from agno.eval import run_evals
    from agno.scorer import JudgeScorer

    async def resolve(run):
        if outage:
            raise ConnectionError("private")
        return []

    judge = JudgeScorer("openai:gpt-6.1-terra", reference=resolve)
    judge._evaluator = SimpleNamespace(arun=AsyncMock())
    group = EvalSuite("answers", (Case("q", "q", agent=StubAgent(), scorers=[judge]),))
    report = run_evals([group])
    row = report.results["answers"].results[0]
    assert report.exit_code == (2 if outage else 1)
    assert row.scorer_results[0].status == ("ERROR" if outage else "FAIL")
    if outage:
        assert "ConnectionError" in row.error and "private" not in row.error
    judge._evaluator.arun.assert_not_awaited()


def test_tag_runners_and_offline_listing(tmp_path):
    from agno.eval import SearchCase, SearchEval, arun_evals, run_evals
    from agno.eval.metrics import HitRate

    calls = []
    search = SearchEval(
        search=lambda q: calls.append(q) or [],
        cases=[
            SearchCase("other", "a", tags=["other", "fast"]),
            SearchCase("one", "b", "first", tags=["help", "fast"]),
            SearchCase("two", "c", "second", tags=["help"]),
        ],
        metrics=[HitRate(1, 1)],
    )
    suite = EvalSuite("answers", [_make_case()])
    group = [search, suite]
    target = tmp_path / "report.json"
    args = [
        "--suite",
        "search",
        "--name",
        "first",
        "--tag",
        "fast",
        "--limit",
        "1",
        "--json-output",
        str(target),
    ]
    assert cli(group, argv=[*args, "--list"]) == 0
    assert json.loads(target.read_text())["evaluations"]["search"] == [
        {"query": "one", "name": "first", "tags": ["help", "fast"]}
    ]
    assert cli(group, argv=["--tag", "missing"]) == 2
    assert cli(suite, argv=["--tag", "help"]) == 2
    assert cli(search, argv=["--tag", "missing", "--list"]) == 2
    assert calls == []
    assert cli(group, argv=args) == 0 and calls == ["one"]
    data = json.loads(target.read_text())
    assert data["status"] == "PASS"
    assert data["configuration"]["search"]["tag"] == "fast"
    assert data["evaluations"]["search"]["configuration"]["tag"] == "fast"
    for report in (
        run_evals(group, suite="search", tag="help"),
        asyncio.run(arun_evals([search], tag="help")),
    ):
        assert [r.query for r in report.results["search"].results] == ["one", "two"]
    with pytest.raises(ValueError, match="tag"):
        run_evals([suite], tag="help")


@pytest.mark.parametrize("target", ["agent", "team"])
@pytest.mark.parametrize("override", [False, True])
async def test_grounding_uses_case_and_target_scope(target, override):
    from unittest.mock import AsyncMock

    from agno.knowledge.document import Document
    from agno.scorer import GroundednessScorer
    from agno.scorer.judge import BinaryJudgeResponse

    runner = StubAgent()
    runner.knowledge_filters = {"org": "one", "department": "default"}
    runner.user_id = "owner"
    search = AsyncMock(return_value=[Document(id="a", content="evidence")])
    scorer = GroundednessScorer("openai:test", knowledge=SimpleNamespace(asearch=search))
    scorer._evaluator = SimpleNamespace(
        arun=AsyncMock(return_value=SimpleNamespace(content=BinaryJudgeResponse(passed=True, reason="ok")))
    )
    case = Case(
        name="filtered",
        input="q",
        scorer=scorer,
        knowledge_filters={"department": "allowed"} if override else None,
        user_id="caller" if override else None,
        **{target: runner},
    )
    result = (await arun_cases([case])).results[0]
    assert result.error is None and result.score.passed
    search.assert_awaited_once_with(
        "q",
        user_id="caller" if override else "owner",
        filters={"org": "one", "department": "allowed" if override else "default"},
    )
    assert runner.knowledge_filters["department"] == "default"


@pytest.mark.parametrize("validation", [False, True])
async def test_reference_errors_do_not_publish_private_inputs(validation):
    from unittest.mock import AsyncMock

    from pydantic import BaseModel

    from agno.scorer import JudgeScorer

    class Credentials(BaseModel):
        password: int

    def resolve(run, case):
        assert case.name == "private"
        if validation:
            Credentials.model_validate({"password": "synthetic-private-value"})
        raise ValueError("synthetic-private-value")

    scorer = JudgeScorer("openai:test", reference=resolve)
    scorer._evaluator = SimpleNamespace(arun=AsyncMock())
    case = Case(name="private", input="q", agent=StubAgent(), scorer=scorer)
    suite_result = await arun_cases([case])
    result = suite_result.results[0]
    assert result.score is None
    assert ("ValidationError" if validation else "ValueError") in result.error
    assert "synthetic-private-value" not in json.dumps(suite_result.to_dict())
    scorer._evaluator.arun.assert_not_awaited()


def test_cli_prints_each_case_as_it_finishes(monkeypatch, capsys):
    _install_fake_evals(monkeypatch)
    interrupted = StubAgent(error=KeyboardInterrupt())
    cases = [_make_case(StubAgent(output=_output(content="first answer")), name="one"), _make_case(interrupted)]
    for selected in (cases, [EvalSuite("s", cases)]):
        with pytest.raises(KeyboardInterrupt):
            cli(selected, argv=[])
        assert "first answer" in capsys.readouterr().out


def test_payload_keeps_text_and_scorer_detail(tmp_path):
    from datetime import date

    from agno.scorer import CodeScorer, Score

    answer = "See /docs/task-management-overview, token: 5"
    scorer = CodeScorer(lambda run, expected: Score(1.0, True, "ok", {"day": date(2026, 1, 1), "max_tokens": 5}))
    dest = tmp_path / "out.json"
    case = Case("dated", "q", agent=StubAgent(output=_output(content=answer)), scorers=[scorer], tags=("smoke",))
    assert cli((c for c in [case]), argv=["--tag", "smoke", "--json-output", str(dest)]) == 0
    payload = json.loads(dest.read_text())
    assert payload["summary"]["status"] == "PASS" and not payload["sampled"]
    assert payload["cases"][0]["output"] == answer
    assert payload["cases"][0]["scorers"][0]["detail"] == {"day": "2026-01-01", "max_tokens": 5}


def test_duplicate_case_names_are_rejected_when_the_suite_is_created(monkeypatch):
    _install_fake_evals(monkeypatch)
    agent = StubAgent()
    refund = _make_case(agent, name="policy", input="Refund days?", tags=("refund",))
    ship = _make_case(agent, name="policy", input="Ship days?", tags=("ship",))
    with pytest.raises(ValueError, match="duplicate case name"):
        EvalSuite("s", (refund, ship))
    assert not agent.run_count
    # A plain case list still runs, and its runs refuse to compare.
    first, second = run_cases([refund, ship]), run_cases([refund, ship])
    assert first.passed == 2
    with pytest.raises(ValueError, match="unique case names"):
        second.compare(first)


def test_saved_metadata_drops_credentials_and_keeps_settings(tmp_path):
    from agno.scorer import OutputScorer

    case = Case("one", "q", agent=StubAgent(), scorers=[OutputScorer()])
    dest = tmp_path / "out.json"
    metadata = {
        "api_key": "dummy-123",
        "dbpassword": "dummy-000",
        "max_tokens": 256,
        "model": {"id": "m", "access_token": "dummy-456", "chunk_size_tokens": 64, "client_secret": "dummy-789"},
    }
    assert cli([case], argv=["--json-output", str(dest)], metadata=metadata) == 0
    payload = json.loads(dest.read_text())
    assert payload["metadata"] == {"max_tokens": 256, "model": {"id": "m", "chunk_size_tokens": 64}}


def test_selection_of_every_case_keeps_thresholds():
    from agno.eval.metrics import Cost
    from agno.scorer import OutputScorer

    cases = [Case("one", "q", tags=("smoke",)), Case("two", "r", tags=("smoke",))]
    ev = EvalSuite("cost", cases, agent=StubAgent(), scorers=[OutputScorer()], metrics=[Cost(max_cost=0.03)])
    for report in (ev.run(), ev.run(tag="smoke"), run_cases(ev, tag="smoke")):
        assert not report.sampled and report.failed == 0 and report.status == "FAIL"
    subset = ev.run(name="one")
    assert subset.sampled and subset.status == "PASS"


def test_cli_metadata_failure_stops_before_the_run(tmp_path):
    from agno.scorer import OutputScorer

    agent = StubAgent()
    case = Case("one", "q", agent=agent, scorers=[OutputScorer()])
    assert cli([case], argv=["--json-output", str(tmp_path / "out.json")], metadata=lambda: 1 / 0) == 2
    assert not agent.run_count
