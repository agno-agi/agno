"""A suite comparison should require only recorded answers and grades."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from agno.eval import Case, EvalSuite, SearchCase, SearchEval, SuiteComparison, run_cases, run_evals
from agno.eval.comparison import compare_runs, compare_saved
from agno.metrics import RunMetrics
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.scorer import OutputScorer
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


def test_cases_align_by_name_and_missing_evidence_is_not_scored():
    a = agent("yes")
    suite = EvalSuite(
        "s",
        [Case(n, n, scorers=[OutputScorer(required="yes")]) for n in ("same", "question", "check", "removed")],
        agent=a,
    )
    before = suite.run()
    common, q, check, _ = suite.cases
    changed = replace(
        suite,
        cases=[
            replace(q, input="new"),
            replace(check, scorers=[OutputScorer(required="no")]),
            common,
            replace(common, name="added"),
        ],
    )
    after = changed.run(agent=agent("no"))
    comp = after.compare(before)
    assert comp.cases[0].outcome == "regressed"
    assert comp.summary.counts == {"regressed": 1, "changed": 1, "unchanged": 1, "removed": 1, "added": 1}
    assert comp.summary.comparable == 2
    for row in comp.cases:
        if row.outcome in ("added", "removed", "changed"):
            assert not row.deltas and all(s.delta is None for s in row.scorers)
    assert suite.run(name="same").compare(before).summary.counts == {"unchanged": 1}
    legacy = before.to_dict()
    legacy.pop("manifest")
    assert compare_runs("new", after.to_dict(), "old", legacy, suite_id="s").summary.counts == comp.summary.counts
    missing = before.to_dict()
    missing["cases"].pop()
    assert compare_runs("new", missing, "old", before.to_dict()).summary.counts["error"] == 1
    duplicated = before.to_dict()
    duplicated["cases"].append(duplicated["cases"][0])
    with pytest.raises(ValueError, match="unique case names"):
        compare_runs("new", duplicated, "old", before.to_dict())


def test_skips_errors_and_cancellation_do_not_change_pass_rate():
    suite = EvalSuite("s", [Case("one", "q"), Case("two", "q")], agent=agent("ok"), scorers=[OutputScorer()])
    baseline = suite.run()
    failed = suite.run(agent=StubAgent(error=RuntimeError("offline")))
    assert failed.compare(baseline).summary.counts == {"error": 2}
    cancelled = suite.run(agent=StubAgent(output=RunOutput(status=RunStatus.cancelled)))
    assert cancelled.compare(baseline).summary.counts == {"skipped": 2}
    assert not cancelled.compare(baseline).summary.comparable


def test_duplicate_case_names_are_rejected_only_when_compared():
    case = Case("answer", "q", agent=agent("ok"), scorers=[OutputScorer()])
    before, after = run_cases([case, case]), run_cases([case, case])
    assert len(after.results) == 2
    with pytest.raises(ValueError, match="unique case names"):
        after.compare(before)
    with pytest.raises(ValueError, match="unique case names"):
        compare_saved(after.to_dict(), before.to_dict(), suite_id="cases")
    with pytest.raises(ValueError, match="duplicate scorer"):
        Case("x", "q", scorers=[OutputScorer(), OutputScorer()])


def test_saved_reports_of_different_evaluation_types_do_not_compare():
    search = SearchEval(id="s", search=lambda q: [{"id": 1}], cases=[SearchCase("q", 1, "answer")])
    suite = EvalSuite("s", [Case("answer", "q", scorers=[OutputScorer()])], agent=agent("ok"))
    for candidate, baseline in (
        (search.run().to_dict(), suite.run().to_dict()),
        (run_evals([suite]).to_dict(), run_evals([search]).to_dict()),
    ):
        with pytest.raises(ValueError, match="same evaluation type"):
            compare_saved(candidate, baseline)
    assert compare_saved(search.run().to_dict(), run_evals([search]).to_dict()).summary.counts == {"unchanged": 1}


@pytest.mark.parametrize(
    "before, after, outcome",
    [
        ([], [], "unchanged"),
        ([], ["b"], "regressed"),
        (["b"], [], "improved"),
    ],
)
def test_empty_controls_excluded_from_paired_ranking(before, after, outcome):
    def run(ids):
        return SearchEval(
            cases=[SearchCase("positive", "a"), SearchCase("negative", "b", expect_empty=True)],
            search=lambda q: [{"id": "a"}] if q == "positive" else [{"id": key} for key in ids],
        ).run()

    report = run(after).compare(run(before))
    negative = next(case for case in report.cases if case.name == "negative")
    assert negative.outcome == outcome
    for key in ("reciprocal_rank", "source_found"):
        assert report.summary.paired[key] == {"count": 1, "baseline": 1, "candidate": 1, "delta": 0}


def test_followups_require_distinct_nonblank_questions():
    check = OutputScorer(min_followups=3)
    output = RunOutput(content="answer", followups=[" ", "", " Straße ", "STRASSE", "More?", " more? "])
    assert not check.score(output).passed
    output.followups.append("Why?")
    assert check.score(output).passed


def test_skipped_judge_has_no_delta(monkeypatch):
    from tests.unit.eval.test_suite import _install_fake_evals

    judges, _ = _install_fake_evals(monkeypatch)
    suite = EvalSuite(
        "s", [Case("answer", "q", criteria="accurate")], agent=agent("ok"), short_circuit=True, scorers=[OutputScorer()]
    )
    baseline = suite.run()
    failed = suite.run(agent=agent(""))
    assert len(judges) == 1
    scorer = next(s for s in failed.compare(baseline).cases[0].scorers if s.name == "criteria")
    assert scorer.candidate.status == "SKIPPED" and scorer.candidate.reason and scorer.delta is None
    assert json.loads(failed.compare(baseline).model_dump_json())["summary"]["comparable"] == 1


def test_target_without_id_uses_case_name_and_failure_explains_the_verdict():
    suite = EvalSuite("s", [Case("question", "q")], agent=agent("ok", id=None), scorers=[OutputScorer()])
    before = suite.run()
    after = suite.run(agent=agent("", id=None))
    row = after.compare(before).cases[0]
    assert row.baseline.agent_id == row.candidate.agent_id == "question"
    assert row.candidate.reason == row.scorers[0].candidate.reason


def test_invalid_checks_are_rejected_before_agent_calls():
    target = agent("ok")
    with pytest.raises(TypeError, match="CodeScorer"):
        EvalSuite("s", [Case("one", "q")], agent=target, scorers=[lambda run: False]).run()
    with pytest.raises(TypeError, match="expected_tool_calls"):
        Case("x", "q", expected_tool_calls="lookup")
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
