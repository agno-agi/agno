"""A suite comparison should require only recorded answers and grades."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from agno.eval import Case, EvalSuite, SuiteComparison
from agno.eval.comparison import compare_runs
from agno.metrics import RunMetrics
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.scorer import JudgeScorer, OutputScorer
from tests.unit.eval.test_suite import StubAgent


def agent(text, **kwargs):
    return StubAgent(
        output=RunOutput(
            status=RunStatus.completed, content=text, model="actual", run_id="run", metrics=RunMetrics(cost=0.25)
        ),
        **kwargs,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent", "team"])
async def test_override_is_temporary_and_selection_never_binds(kind):
    a, b = agent("before"), agent("after")
    a.instructions, b.instructions = "v1", "v2"
    a.model = SimpleNamespace(id="original", api_key="secret-value")
    b.model = SimpleNamespace(id="new", api_key="secret-value")
    cases = [Case("capital", "Capital?", tags=("smoke",)), Case("other", "Other?")]
    suite = EvalSuite("docs", cases, **{kind: a}, scorers=[OutputScorer(required="after")])
    first = await suite.arun(tag="smoke")
    second = await suite.arun(name="capital", **{kind: b})
    third = await suite.arun(name="capital")
    assert [r.results[0].output for r in [first, second, third]] == ["before", "after", "before"]
    assert len(set(a.session_ids + b.session_ids)) == 3
    assert len(second.results[0].scorer_results) == 1
    report = second.compare(first)
    assert report.summary.counts == {"improved": 1}
    assert report.cases[0].candidate.model_id == "actual"
    assert report.cases[0].candidate.target["model_id"] == "new"
    assert report.cases[0].cost_delta == 0
    assert report.cases[0].candidate.run_id == "run"
    assert "secret-value" not in report.model_dump_json()
    assert SuiteComparison.model_validate_json(report.model_dump_json()) == report
    assert second.compare(first) == report and a.run_count == 2 and b.run_count == 1
    with pytest.raises(ValueError):
        await suite.arun(agent=a, team=b)
    assert a.run_count + b.run_count == 3


def test_named_scorers_survive_reordering_and_surface_hidden_regressions():
    a, b = agent("hello"), agent("goodbye")
    checks = [OutputScorer(name="hello", required="hello"), OutputScorer(name="length", min_chars=20)]
    suite = EvalSuite("s", [Case("first", "q"), Case("second", "r")], agent=a, scorers=checks)
    before = suite.run()
    after = replace(suite, cases=suite.cases[::-1], scorers=checks[::-1]).run(agent=b)
    comp = after.compare(before)
    assert comp.summary.comparable == 2 and comp.summary.counts == {"unchanged": 2}
    assert comp.summary.pass_rate_delta == 0
    for row in comp.cases:
        assert {s.name: s.delta for s in row.scorers} == {"hello": -1, "length": 0}
        assert "missing hello" in row.scorers[0].candidate.reason
    with pytest.raises(ValueError, match="same suite"):
        replace(suite, id="different").run().compare(before)


def test_definitions_and_missing_evidence_are_never_scored_as_changes():
    a = agent("yes")
    suite = EvalSuite(
        "s",
        [
            Case(n, n, scorers=[OutputScorer(required="yes")])
            for n in ("same", "question", "reference", "check", "removed")
        ],
        agent=a,
    )
    before = suite.run()
    common, q, ref, check, _ = suite.cases
    changed = replace(
        suite,
        cases=[
            replace(q, input="new"),
            replace(ref, expected="new"),
            replace(check, scorers=[OutputScorer(required="no")]),
            common,
            replace(common, name="added"),
        ],
    )
    after = changed.run(agent=agent("no"))
    comp = after.compare(before)
    assert comp.cases[0].outcome == "regressed"
    assert comp.summary.counts == {"changed": 3, "regressed": 1, "removed": 1, "added": 1}
    assert comp.summary.comparable == 1 and comp.summary.pass_rate_delta == -1
    for row in comp.cases[1:]:
        assert row.cost_delta is row.duration_delta_seconds is None
        assert all(s.delta is None for s in row.scorers)
    assert suite.run(name="same").compare(before).summary.counts == {"filtered": 4, "unchanged": 1}
    legacy = before.to_dict()
    legacy.pop("manifest")
    old = compare_runs("new", after.to_dict(), "old", legacy, suite_id="s")
    assert old.summary.counts == {"insufficient_evidence": 6}
    assert old.summary.pass_rate_delta is None and not old.summary.comparable
    missing = before.to_dict()
    missing["cases"].pop()
    assert compare_runs("new", missing, "old", before.to_dict()).summary.counts["insufficient_evidence"] == 1


def test_skips_errors_and_cancellation_do_not_change_pass_rate():
    suite = EvalSuite("s", [Case("one", "q"), Case("two", "q")], agent=agent("ok"), scorers=[OutputScorer()])
    baseline = suite.run()
    failed = suite.run(agent=StubAgent(error=RuntimeError("offline")))
    assert failed.compare(baseline).summary.counts == {"error": 2}
    cancelled = suite.run(agent=StubAgent(output=RunOutput(status=RunStatus.cancelled)))
    assert cancelled.compare(baseline).summary.counts == {"cancelled": 1, "skipped": 1}
    assert not cancelled.compare(baseline).summary.comparable


def test_duplicate_names_and_duplicate_criterion_are_rejected_before_execution():
    case = Case("answer", "q", scorers=[OutputScorer()])
    with pytest.raises(ValueError, match="duplicate case"):
        EvalSuite("s", [case, case], agent=agent("ok"))
    with pytest.raises(ValueError, match="duplicate scorer"):
        Case("x", "q", scorers=[OutputScorer(), OutputScorer()])
    with pytest.raises(ValueError, match="criterion"):
        Case("x", "q", criteria="accurate", scorers=[JudgeScorer("openai:gpt-6.1-terra", criteria="accurate")])
    with pytest.raises(ValueError, match="nonblank"):
        Case("  ", "q")


def test_followups_require_distinct_nonblank_questions():
    check = OutputScorer(min_followups=3)
    output = RunOutput(content="answer", followups=[" ", "", " Straße ", "STRASSE", "More?", " more? "])
    assert not check.score(output).passed
    output.followups.append("Why?")
    assert check.score(output).passed


def test_changed_rubric_and_skipped_judge(monkeypatch):
    from tests.unit.eval.test_suite import _install_fake_evals

    judges, _ = _install_fake_evals(monkeypatch)
    suite = EvalSuite(
        "s", [Case("answer", "q", criteria="accurate")], agent=agent("ok"), short_circuit=True, scorers=[OutputScorer()]
    )
    baseline = suite.run()
    after = replace(suite, cases=[replace(suite.cases[0], criteria="concise")]).run()
    assert after.compare(baseline).summary.counts == {"changed": 1}
    failed = suite.run(agent=agent(""))
    assert len(judges) == 2
    scorer = next(s for s in failed.compare(baseline).cases[0].scorers if s.name == "criteria")
    assert scorer.candidate.status == "SKIPPED" and scorer.candidate.reason and scorer.delta is None
    assert json.loads(failed.compare(baseline).model_dump_json())["summary"]["comparable"] == 1


def test_unknown_target_stays_unknown_and_failure_explains_the_verdict():
    suite = EvalSuite("s", [Case("question", "q")], agent=agent("ok", id=None), scorers=[OutputScorer()])
    before = suite.run()
    after = suite.run(agent=agent("", id=None))
    row = after.compare(before).cases[0]
    assert row.baseline.agent_id is row.candidate.agent_id is None
    assert row.candidate.reason == row.scorers[0].candidate.reason


def test_stable_case_definition_across_deployments():
    from pydantic import BaseModel

    from agno.filters import EQ
    from agno.media import Image
    from agno.models.message import Message

    class Reference(BaseModel):
        price: int

    def run(prompt, image=b"original", price=10, region="uk"):
        target = agent("ok")
        target.instructions = prompt
        case = Case(
            "price",
            Message(role="user", content="Price?", images=[Image(content=image)]),
            expected=Reference(price=price),
            knowledge_filters=[EQ("region", region)],
            scorers=[OutputScorer()],
        )
        return EvalSuite("catalog", [case], agent=target).run()

    before = run("old instructions")
    after = run("new instructions")
    report = after.compare(before)
    assert report.summary.counts == {"unchanged": 1}
    row = report.cases[0]
    assert row.baseline.target["prompt_fingerprint"] != row.candidate.target["prompt_fingerprint"]
    assert "instructions" not in report.model_dump_json()
    for change in ({"image": b"new"}, {"price": 20}, {"region": "us"}):
        assert run("new instructions", **change).compare(before).summary.counts == {"changed": 1}


def test_invalid_checks_are_rejected_before_agent_calls():
    target = agent("ok")
    with pytest.raises(TypeError, match="CodeScorer"):
        EvalSuite("s", [Case("one", "q")], agent=target, scorers=[lambda run: False]).run()
    with pytest.raises(TypeError, match="expected_tool_calls"):
        Case("x", "q", expected_tool_calls="lookup")
    with pytest.raises(ValueError, match="criteria"):
        Case("x", "q", criteria="  ")
    with pytest.raises(ValueError, match="suite id"):
        EvalSuite(" ", [Case("one", "q", criteria="clear")], agent=target).run()
    assert target.run_count == 0


def test_cli_reports_each_verdict_once_and_counts_named_checks(monkeypatch, capsys):
    from agno.eval import cli
    from tests.unit.eval.test_suite import _install_fake_evals

    _install_fake_evals(monkeypatch)
    suite = EvalSuite("s", [Case("one", "q", criteria="clear")], agent=agent("ok"), scorers=[OutputScorer(name="text")])
    assert cli(suite, argv=[]) == 0
    text = capsys.readouterr().out
    assert "2/2" in text and "text PASS" in text and "criteria PASS" in text
    assert "Judge:" not in text
    assert cli(suite, argv=["-v"]) == 0
    verbose = capsys.readouterr().out
    assert verbose.count("text PASS") == verbose.count("criteria PASS") == 1
    bad = replace(suite, scorers=[OutputScorer(), OutputScorer()])
    assert cli(bad, argv=["--list"]) == 2
    assert cli([bad], argv=["--list"]) == 2
    assert "duplicate scorer" in capsys.readouterr().out


def test_string_judge_model_works_for_suite_and_case_without_duplicate_calls():
    from unittest.mock import AsyncMock, patch

    from agno.agent import Agent
    from agno.eval.agent_as_judge import BinaryJudgeResponse

    target = agent("answer")
    suite = EvalSuite(
        "s",
        [Case("one", "q", criteria="clear"), Case("two", "r", criteria="brief", judge_model="openai:gpt-5.6-luna")],
        agent=target,
        judge_model="openai:gpt-6.1-terra",
    )
    response = RunOutput(status=RunStatus.completed, content=BinaryJudgeResponse(passed=True, reason="ok"))
    with patch.object(Agent, "arun", new=AsyncMock(return_value=response)) as judge:
        first, second = suite.run(), suite.run()
        assert first.passed == second.passed == 2
        assert second.compare(first).summary.counts == {"unchanged": 2}
        assert judge.await_count == 4
    assert [r.scorer_results[0].model_id for r in first.results] == ["gpt-6.1-terra", "gpt-5.6-luna"]
