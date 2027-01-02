"""Offline reliability checks. No external providers, knowledge stores or judges."""

import json
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agno.eval import Case, EvalSuite, RepeatedResult, SearchCase, SearchEval, SuiteResult, cli, run_evals
from agno.eval.comparison import compare_saved
from agno.eval.metrics import MRR, Cost, ErrorRate, HitRate
from agno.metrics import RunMetrics
from agno.models.response import ToolExecution
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.scorer import OutputScorer
from tests.unit.eval.test_suite import StubAgent


class Reader:
    id = "docs"

    def __init__(self, answers, costs=None):
        self.answers = iter(answers)
        self.costs = iter(costs) if costs else None
        self.calls = []

    async def arun(self, input, session_id, **kwargs):
        self.calls.append((input, session_id))
        item = next(self.answers)
        if isinstance(item, Exception):
            raise item
        yield SimpleNamespace(event="RunContent", content=item)
        yield SimpleNamespace(event="RunCompleted")
        yield RunOutput(
            status=RunStatus.completed,
            content=item,
            metrics=RunMetrics(
                input_tokens=5, output_tokens=2, total_tokens=7, cost=next(self.costs) if self.costs else None
            ),
            tools=[ToolExecution(tool_name="lookup")],
        )


def suite(reader, *cases, metrics=()):
    return EvalSuite(
        "docs",
        cases or [Case("one", "question")],
        agent=reader,
        scorers=[OutputScorer(required="yes", name="answer")],
        metrics=metrics,
    )


def test_reliability_and_evidence():
    reader = Reader(["yes", "yes", "no", "no", "yes", "no", "no", RuntimeError("offline"), "yes", "yes", "no", "no"])
    report = suite(reader, *(Case(key, key) for key in ("good", "varies", "bad", "error"))).run(repeat=3)
    assert isinstance(report, RepeatedResult)
    assert len(reader.calls) == 12 and len({session for _, session in reader.calls}) == 12
    assert len({r.id for r in report.runs}) == 3
    assert report.status == "ERROR"
    s = report.aggregate
    assert (s["total_cases"], s["executions"], s["passed"], s["failed"], s["errors"], s["skipped"]) == (
        4,
        12,
        5,
        6,
        1,
        0,
    )
    assert s["pass_rate"] == 5 / 12
    assert [c["classification"] for c in s["cases"]] == ["always_passed", "inconsistent", "always_failed", "incomplete"]
    case = s["cases"][1]
    assert case["outcomes"] == ["PASS", "FAIL", "PASS"] and case["pass_rate"] == 2 / 3
    assert case["scorers"]["answer"] == {"PASS": 2, "FAIL": 1}
    assert "missing yes" in case["reasons"][0]["reason"]
    assert "offline" in report.runs[1].results[3].error
    assert s["latency"]["completion_ms"]["count"] == 11
    assert s["tokens"] == {"input_tokens": 55, "output_tokens": 22, "total_tokens": 77}
    assert s["tool_calls"] == 11 and s["tools"] == {"lookup": 11}
    assert s["spend"]["total_cost"] == {"count": 0, "total": 12, "subtotal": None, "average": None}


@pytest.mark.asyncio
async def test_turns_and_setup_use_fresh_sessions_per_repetition():
    events = []

    async def setup(*, session_id):
        events.append(("setup", session_id))
        return session_id

    def cleanup(context, result):
        assert context == result.session_id
        events.append(("teardown", context))

    reader = Reader(["yes"] * 6)
    first = Case("start", "hi", session_id="thread", setup=setup, teardown=cleanup)
    second = Case("followup", "more", session_id="thread")
    control = Case("control", "more", session_id="control")
    ev = suite(StubAgent(), first, second, control)
    report = await ev.arun(repeat=2, agent=reader)
    assert report.status == "PASS" and ev.agent.run_count == 0
    ids = [session for _, session in reader.calls]
    assert ids[0] == ids[1] and ids[3] == ids[4] and len(set(ids)) == 4
    assert not {"thread", "control"}.intersection(ids)
    assert events == [(label, id_) for id_ in (ids[0], ids[3]) for label in ("setup", "teardown")]
    assert first.session_id == "thread"


def test_cost_coverage_and_each_full_run_gates():
    report = suite(Reader(["yes"] * 3, [0.0, 0.0, 0.9]), metrics=[Cost(max_cost=0.4)]).run(repeat=3)
    assert report.measurements[0].value == pytest.approx(0.3) and report.measurements[0].passed is None
    assert report.status == "FAIL" and report.aggregate["metric_failures"][0]["run"] == 3
    mixed = suite(Reader(["yes"] * 3, [0.0, None, 0.4])).run(repeat=3)
    assert mixed.aggregate["spend"]["total_cost"] == {"count": 2, "total": 3, "subtotal": 0.4, "average": 0.2}


def test_cancelled_aborts_later_cases_suites_and_rounds():
    reader = StubAgent(output=RunOutput(status=RunStatus.cancelled))
    later = Reader(["yes"])
    group = run_evals([suite(reader, Case("a", "a"), Case("b", "b")), replace(suite(later), id="later")], repeat=3)
    assert group.exit_code == 2 and reader.run_count == 1 and not later.calls
    assert group.results["docs"].aggregate["skipped"] == 5
    assert group.results["later"].aggregate["skipped"] == 3
    assert group.results["docs"].runs[0].status == "CANCELLED"


def test_select_list_and_compare_offline(tmp_path, capsys):
    reader = Reader(["yes", "no", "yes", "yes"])
    ev = suite(reader, Case("guide", "guide?", tags=["docs"]), Case("other", "unselected"), metrics=[Cost(0)])
    other = replace(ev, id="other")
    before, after, diff = (tmp_path / f"{i}.json" for i in range(3))
    setup = []

    def main(*args):
        return cli([other, ev], argv=["--suite", "docs", *map(str, args)], setup=lambda: setup.append(1))

    assert main("--repeat", 2, "--list") == 0
    assert main("--repeat", 0) == 2 and not reader.calls and not setup
    for path, code in ((before, 1), (after, 0)):
        assert main("--tag", "docs", "--name", "guide", "--repeat", 2, "--json-output", path) == code
    payload = json.loads(before.read_text())["evaluations"]["docs"]
    assert payload["configuration"]["repeat"] == 2 and payload["aggregate"]["sampled"]
    assert len(payload["runs"]) == 2 and payload["runs"][1]["cases"][0]["question"] == "guide?"
    assert payload["runs"][0]["measurements"][0]["passed"] is None
    assert main("--compare", before, after, "--json-output", diff) == 0
    comparison = json.loads(diff.read_text())
    assert comparison["summary"]["pass_rate_delta"] == 0.5
    assert comparison["cases"][0]["outcome"] == "improved"
    assert [q for q, _ in reader.calls] == ["guide?"] * 4 and len(setup) == 4
    assert "inconsistent" in capsys.readouterr().out


def test_comparison_changed_checks_questions_and_errors():
    base = suite(Reader(["yes", "no", "no"])).run(repeat=3)
    better = suite(Reader(["yes", "yes", "no"])).run(repeat=3)
    assert better.compare(base).summary.counts == {"improved": 1}
    failed = suite(Reader([RuntimeError(), "no"])).run(repeat=2)
    assert failed.compare(base).summary.comparable == 0
    for ev in (
        suite(Reader(["yes"] * 2), Case("one", "changed")),
        replace(suite(Reader(["yes"] * 2)), scorers=[OutputScorer(required="y", name="answer")]),
    ):
        change = ev.run(repeat=2).compare(base)
        assert change.summary.counts == {"changed": 1} and change.summary.pass_rate_delta is None


def test_search_ranking_variation_metrics_and_sample():
    calls = []
    answers = iter([[1, 2], [2, 1], [1, 3]])

    def search(query):
        calls.append(query)
        return [{"id": v} for v in next(answers)]

    ev = SearchEval(cases=[SearchCase("q", 1)], search=search, metrics=[HitRate(1, 0.6), MRR(2)])
    report = ev.run(repeat=3)
    assert report.status == "FAIL" and calls == ["q"] * 3
    assert report.aggregate["varying_rankings"] == ["q"]
    assert report.aggregate["cases"][0]["classification"] == "always_passed"
    assert report.measurements[0].value == 2 / 3 and report.measurements[1].value == pytest.approx(2.5 / 3)
    assert report.aggregate["metric_failures"][0]["run"] == 2
    sample = SearchEval(
        cases=[SearchCase(str(n), 1, tags=["docs"]) for n in range(6)], search=lambda q: [], metrics=[HitRate(1, 1)]
    )
    result = sample.run(tag="docs", workers=1, limit=2, repeat=3)
    assert [[q.query for q in run.results] for run in result.runs] == [["0", "3"]] * 3
    assert result.status == "PASS" and result.measurements[0].passed is None


def test_search_errors_and_corpus_revision(monkeypatch):
    def search(q):
        if q == "broken":
            raise RuntimeError()
        return [{"id": 1}]

    ev = SearchEval(
        cases=[SearchCase("q", 1), SearchCase("broken", 1)], search=search, corpus=object(), metrics=[ErrorRate(0.5)]
    )
    monkeypatch.setattr(
        "agno.eval.search.validate_corpus",
        AsyncMock(side_effect=["r1", "r1", "r2", "r2", "r1", "r2", ValueError("corpus"), "r1"]),
    )
    before, after, mixed, partial = (ev.run(repeat=2) for _ in range(4))
    assert before.status == "PASS" and before.aggregate["errors"] == 2
    assert mixed.status == "ERROR" and not mixed.measurements
    for candidate in (after, mixed):
        with pytest.raises(ValueError, match="corpus"):
            candidate.compare(before)
    assert partial.status == "ERROR" and partial.aggregate["skipped"] == 2
    assert "corpus" in partial.runs[0].error and partial.runs[1].total == 2


@pytest.mark.asyncio
async def test_sync_timeouts_do_not_exceed_capacity_in_the_next_round():
    release = Event()
    calls = []

    def blocked(query):
        calls.append(query)
        release.wait(2)
        return []

    try:
        ev = SearchEval(search=blocked, cases=[SearchCase("q", 1)], workers=1, timeout=0.05, queue_timeout=0.05)
        report = await ev.arun(repeat=2)
        assert calls == ["q"] and report.aggregate["errors"] == 2
        assert "waiting for a search worker" in report.runs[1].results[0].error
    finally:
        release.set()


def test_one_is_the_original_contract_and_invalid_counts_never_run():
    reader = Reader(["yes", "yes"])
    ev = suite(reader, Case("one", "q", session_id="fixed"))
    for count in (False, True, 0, -1, 1.2, "3"):
        with pytest.raises(ValueError, match="repeat"):
            ev.run(repeat=count)
    a, b = ev.run(), ev.run(repeat=1)
    assert isinstance(b, SuiteResult) and reader.calls == [("q", "fixed")] * 2
    assert a.to_dict().keys() == b.to_dict().keys() and "runs" not in b.to_dict()
    assert compare_saved(b.to_dict(), a.to_dict()).summary.comparable == 1


def test_setup_error_keeps_earlier_rounds_and_teardown_error_is_visible(tmp_path):
    reader = Reader(["yes", "yes"])
    calls = []

    def setup():
        calls.append(1)
        if len(calls) == 2:
            raise ValueError("no fixture")

    def teardown(ctx, result):
        if len(calls) == 3:
            raise ValueError("cleanup failed")

    path = tmp_path / "out.json"
    ev = suite(reader, Case("one", "q", teardown=teardown))
    assert cli(ev, argv=["--repeat", "3", "--json-output", str(path)], setup=setup) == 2
    saved = json.loads(path.read_text())["evaluations"]["docs"]
    assert len(reader.calls) == 2
    assert saved["aggregate"]["cases"][0]["outcomes"] == ["PASS", "SKIPPED", "ERROR"]
    assert "no fixture" in saved["runs"][1]["cases"][0]["error"]
    assert "cleanup failed" in saved["runs"][2]["cases"][0]["error"]


def test_search_changed_expectations_and_named_question_are_excluded():
    def run(query="q", expected=1):
        return SearchEval(search=lambda q: [{"id": 1}], cases=[SearchCase(query, expected, name="id")]).run(repeat=2)

    before = run()
    for after in (run("other"), run(expected=2)):
        diff = after.compare(before)
        assert diff.summary.counts == {"changed": 1} and not diff.summary.paired
    ranked = SearchEval(search=lambda q: [{"id": 2}, {"id": 1}], cases=[SearchCase("q", 1, name="id")]).run(repeat=3)
    assert ranked.compare(before).cases[0].deltas["reciprocal_rank"] == -0.5


def test_run_cases_and_group_preserve_hooks_and_revision():
    from agno.eval import run_cases

    reader = Reader(["yes"] * 6)
    ev = suite(reader)
    starts, ends = [], []
    report = run_cases(
        ev, repeat=2, on_case_start=lambda c: starts.append(c.name), on_case_end=lambda c, r: ends.append(r.output)
    )
    assert starts == ["one"] * 2 and ends == ["yes"] * 2 and report.status == "PASS"
    a, b = (run_evals([ev], repeat=2, metadata={"corpus_revision": rev}) for rev in ("a", "b"))
    with pytest.raises(ValueError, match="corpus"):
        compare_saved(a.to_dict(), b.to_dict())


@pytest.mark.asyncio
async def test_task_cancellation_propagates_and_tears_down():
    import asyncio

    entered = asyncio.Event()
    cleaned = []
    reader = StubAgent(delay=60)

    async def setup():
        entered.set()

    ev = suite(reader, Case("long", "question", setup=setup, teardown=lambda ctx, result: cleaned.append(result.name)))
    task = asyncio.create_task(ev.arun(repeat=3))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert cleaned == ["long"] and reader.run_count <= 1


def test_observed_page_changes_invalidate_comparison_and_pooled_rankings():
    def run(revisions):
        versions = iter(revisions)

        def record_page(case, result):
            result.retrieval = {
                "state": "observed",
                "sources": ["/guide"],
                "ranked": ["/guide"],
                "first_rank": 1,
                "pages": [{"path": "/guide", "revision": next(versions)}],
            }

        ev = suite(Reader(["yes", "yes"]), metrics=[HitRate(1)])
        return run_evals([ev], on_case_end=record_page, repeat=2).results["docs"]

    before = run(["r1", "r1"])
    after = run(["r2", "r2"])
    mixed = run(["r1", "r2"])
    assert mixed.status == "ERROR" and not mixed.measurements
    assert before.measurements[0].value == 1
    for candidate in (after, mixed):
        with pytest.raises(ValueError, match="corpus"):
            candidate.compare(before)


def test_repeated_timeouts_keep_teardown_and_no_extra_attempts():
    cleaned = []
    reader = StubAgent(delay=10)
    ev = suite(
        reader, Case("slow", "q", timeout_seconds=0.02, teardown=lambda ctx, result: cleaned.append(result.timed_out))
    )
    result = ev.run(repeat=2)
    assert reader.run_count == 2 and cleaned == [True, True]
    assert result.aggregate["errors"] == result.aggregate["incomplete_streams"] == 2
    assert result.status == "ERROR" and result.aggregate["failed"] == 0
