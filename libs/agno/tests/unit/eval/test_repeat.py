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
    # The failed execution returned no usage. The other eleven reported tokens.
    assert s["spend"]["total_cost"] == {
        "count": 0,
        "total": 12,
        "subtotal": None,
        "average": None,
        "priced_calls": 0,
        "unpriced_calls": 11,
        "call_subtotal": None,
        "cost_source": None,
    }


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
    assert mixed.aggregate["spend"]["total_cost"] == {
        "count": 2,
        "total": 3,
        "subtotal": 0.4,
        "average": 0.2,
        "priced_calls": 2,
        "unpriced_calls": 1,
        "call_subtotal": 0.4,
        "cost_source": None,
    }


def test_repeat_distinguishes_partially_priced_calls_from_complete_cases(capsys):
    from rich.console import Console

    from agno.eval._terminal import _report

    partial = RunMetrics(cost=0.03, priced_calls=1, unpriced_calls=1, cost_source="provider")
    reader = StubAgent(output=RunOutput(status=RunStatus.completed, content="yes", metrics=partial))
    report = suite(reader, metrics=[Cost(max_cost=1)]).run(repeat=2)
    assert report.status == "FAIL"
    assert report.aggregate["spend"]["total_cost"] == {
        "count": 0,
        "total": 2,
        "subtotal": None,
        "average": None,
        "priced_calls": 2,
        "unpriced_calls": 2,
        "call_subtotal": 0.06,
        "cost_source": "provider",
    }
    _report(Console(width=160), report)
    assert "0/2 priced · 2/4 calls priced · call subtotal $0.06000" in capsys.readouterr().out


def test_cancelled_aborts_later_cases_suites_and_rounds():
    reader = StubAgent(output=RunOutput(status=RunStatus.cancelled))
    later = Reader(["yes"])
    group = run_evals(
        [suite(reader, Case("a", "a"), Case("b", "b"), metrics=[Cost()]), replace(suite(later), id="later")], repeat=3
    )
    assert group.exit_code == 2 and reader.run_count == 1 and not later.calls
    assert group.results["docs"].aggregate["skipped"] == 5
    assert group.results["docs"].measurements[0].total == 6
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


def test_real_history_is_scoped_to_user_target_and_round():
    from agno.agent import Agent
    from agno.db.in_memory import InMemoryDb
    from agno.models.message import MessageMetrics
    from agno.models.response import ModelResponse
    from tests.unit.agent.test_tool_execution_toolkit import ScriptedModel

    class Echo(ScriptedModel):
        async def ainvoke_stream(self, messages, **kwargs):
            yield ModelResponse(
                role="assistant",
                content="|".join(m.content for m in messages if m.role == "user"),
                response_usage=MessageMetrics(input_tokens=2, output_tokens=3),
            )

    db = InMemoryDb()
    agent = Agent(
        model=Echo([]), db=db, add_history_to_context=True, cache_session=True, user_id="alice", telemetry=False
    )
    other = Agent(model=Echo([]), db=db, add_history_to_context=True, telemetry=False)
    ev = EvalSuite(
        "history",
        [
            Case("first", "first", agent=agent, session_id="chat"),
            Case("private", "private", agent=agent, user_id="bob", session_id="chat"),
            Case("other", "other", agent=other, user_id="alice", session_id="chat"),
            Case("last", "last", agent=agent, user_id="alice", session_id="chat"),
        ],
        scorers=[OutputScorer()],
    )
    report = ev.run(repeat=2)
    assert report.status == "PASS"
    assert len({r.session_id for run in report.runs for r in run.results}) == 6
    for run in report.runs:
        assert [r.output for r in run.results] == ["first", "private", "other", "first|last"]
    assert report.aggregate["tokens"] == {"input_tokens": 16, "output_tokens": 24, "total_tokens": 40}
    assert report.aggregate["cases"][1]["definition"]["history"] == []


def test_bound_setup_and_mutable_inputs_do_not_bleed_into_later_rounds():
    from functools import partial

    from agno.models.message import Message

    sessions = []
    seen = []

    def seed(session_id):
        sessions.append(session_id)

    async def respond(input, metadata, **kwargs):
        seen.append((input.content, metadata["seen"].copy()))
        input.content = "changed"
        metadata["seen"].append(1)
        yield RunOutput(content="yes", status=RunStatus.completed)

    case = Case(
        "case",
        Message(role="user", content="q"),
        metadata={"seen": []},
        setup=partial(seed, session_id="original"),
        session_id="original",
    )
    ev = suite(SimpleNamespace(id="a", arun=respond), case)
    repeated = ev.run(repeat=2)
    assert seen == [("q", []), ("q", [])] and case.input.content == "q" and case.metadata == {"seen": []}
    assert sessions == [run.results[0].session_id for run in repeated.runs]
    assert len(set(sessions)) == 2 and "original" not in sessions
    ev.run()
    assert sessions[-1] == "original"


def test_comparison_checks_state_including_the_prior_turn():
    def run(plan):
        return suite(
            Reader(["yes"] * 4),
            Case("a", "q", session_id="s", session_state={"plan": plan}),
            Case("b", "more", session_id="s"),
        ).run(repeat=2)

    before = run("internal-value")
    assert "internal-value" not in json.dumps(before.to_dict())
    assert run("internal-value").compare(before).summary.comparable == 2
    assert run("other").compare(before).summary.counts == {"changed": 2}


def test_contextual_judge_rules_and_citation_revisions_are_compared_offline():
    from agno.scorer import GroundednessScorer, Score
    from tests.unit.agent.test_tool_execution_toolkit import ScriptedModel

    def run(terms, rev):
        judge = GroundednessScorer(model=ScriptedModel([]), reference="guide", required_terms=terms)
        judge._ascore_case = AsyncMock(
            return_value=(Score(1, True, detail={"evidence_state": "citations", "revisions": {"/guide": rev}}), None)
        )
        return EvalSuite("s", [Case("q", "q")], agent=Reader(["yes", "yes"]), scorers=[judge]).run(repeat=2)

    before = run(["term"], "r1")
    assert before.status == "PASS"
    assert run(["term"], "r1").compare(before).summary.comparable == 1
    assert run(["changed"], "r1").compare(before).summary.counts == {"changed": 1}
    with pytest.raises(ValueError, match="corpus"):
        run(["term"], "r2").compare(before)


def test_metadata_is_resolved_after_each_setup_and_coverage_survives_preflight_failure():
    versions = []

    def setup():
        versions.append(str(len(versions) + 1))

    ev = suite(Reader(["yes", "yes"]))
    group = run_evals([ev], repeat=2, setup=setup, metadata=lambda: {"corpus_revision": versions[-1]})
    assert group.status == "ERROR"
    assert group.results["docs"].aggregate["corpus_changed"]
    assert group.configuration["docs"]["corpus_revisions"] == ["1", "2"]

    search = SearchEval(
        cases=[SearchCase("q", 1)],
        search=lambda q: [{"id": 1}],
        corpus=AsyncMock(side_effect=[True, RuntimeError("offline")]),
    )
    report = search.run(repeat=2)
    assert report.status == "ERROR" and report.aggregate["attempted"] == 1
    assert report.aggregate["run_errors"] == [{"run": 2, "reason": "RuntimeError: offline"}]
    assert (report.measurements[0].count, report.measurements[0].total) == (1, 2)


def test_repeat_does_not_change_standalone_listing_or_single_comparison_json(tmp_path):
    path = tmp_path / "cases.json"
    reader = Reader(["yes", "yes"])
    ev = suite(reader)

    def listing(repeat):
        assert cli(ev, argv=["--list", "--repeat", str(repeat), "--json-output", str(path)]) == 0
        return json.loads(path.read_text())

    assert listing(1) == listing(3) and not reader.calls
    evidence = ev.run().compare(ev.run()).model_dump()["cases"][0]["candidate"]
    assert "pass_rate" not in evidence and "exclusion_reason" not in evidence


def test_offline_comparisons_reject_inconsistent_rates_and_outcomes():
    base = suite(Reader(["yes", "yes"])).run(repeat=2).to_dict()
    after = suite(Reader(["yes", "no"])).run(repeat=2).to_dict()
    case = after["aggregate"]["cases"][0]
    case["pass_rate"] = 1
    with pytest.raises(ValueError, match="pass rate"):
        compare_saved(after, base)
    case["outcomes"] = ["PASS", "PASS"]
    with pytest.raises(ValueError, match="incomplete repeated report"):
        compare_saved(after, base)


def test_fixed_validation_catalog_does_not_mask_changed_search_index(monkeypatch):
    monkeypatch.setattr("agno.eval.search.validate_corpus", AsyncMock(return_value="catalog"))
    versions = iter(["one", "one", "two", "two", "one", "two"])
    search = SearchEval(
        cases=[SearchCase("q", 1)],
        search=lambda q: [{"id": 1}],
        corpus=object(),
        metadata=lambda: {"corpus_revision": next(versions)},
    )
    before, after, mixed = (search.run(repeat=2) for _ in range(3))
    assert mixed.status == "ERROR" and not mixed.measurements
    with pytest.raises(ValueError, match="corpus"):
        after.compare(before)


def test_opaque_checks_exclude_followups_from_comparable_cases():
    from agno.scorer import Score

    class Custom:
        async def ascore(self, run, expected=None):
            return Score(1, True)

    ev = suite(
        Reader(["yes"] * 8), Case("first", "hi", session_id="s", scorer=Custom()), Case("next", "next", session_id="s")
    )
    baseline = ev.run(repeat=2)
    assert baseline.status == "PASS"
    assert ev.run(repeat=2).compare(baseline).summary.counts == {"skipped": 2}


def test_later_cancellation_marks_earlier_reports_incomplete():
    first = suite(Reader(["yes"]))
    search = SearchEval(id="search", search=lambda q: [{"id": 1}], cases=[SearchCase("q", 1)])
    last = replace(suite(StubAgent(output=RunOutput(status=RunStatus.cancelled))), id="last")
    group = run_evals([first, search, last], repeat=3)
    for key in ("docs", "search"):
        result = group.results[key]
        assert result.aggregate["cases"][0]["outcomes"] == ["PASS", "SKIPPED", "SKIPPED"]
        assert len(result.runs) == 1
        assert result.status == group.to_dict()["evaluations"][key]["status"] == "ERROR"


def test_incomplete_conversation_excludes_only_dependent_turns_from_comparison():
    def run(answers, setup=None):
        ev = suite(
            Reader(answers),
            Case("start", "hello", session_id="thread", setup=setup),
            Case("control", "other", session_id="thread", user_id="other"),
            Case("next", "more", session_id="thread"),
        )
        return json.loads(json.dumps(ev.run(repeat=2).to_dict()))

    base = run(["yes"] * 6)
    missing = run(["yes", "no", "yes", "yes", "yes"], AsyncMock(side_effect=[RuntimeError("seed failed"), None]))
    assert missing["aggregate"]["cases"][2]["pass_rate"] == 0.5
    for candidate, baseline in ((missing, base), (base, missing)):
        comparison = compare_saved(candidate, baseline)
        assert comparison.summary.completed == 3
        assert comparison.summary.comparable == 1 and comparison.summary.pass_rate_delta == 0
        assert {c.name: c.outcome for c in comparison.cases} == {
            "start": "error",
            "control": "unchanged",
            "next": "skipped",
        }
    # A completed turn with a bad answer still supplies real history.
    failed = run(["no", "yes", "no", "yes", "yes", "yes"])
    assert compare_saved(failed, base).summary.counts == {"regressed": 2, "unchanged": 1}


def test_repeated_search_compares_matching_rules():
    def run(match):
        search = SearchEval(
            search=lambda q: [{"id": "a", "content_id": "b"}], cases=[SearchCase("q", "b")], match_on=match
        )
        return json.loads(json.dumps(search.run(repeat=2).to_dict()))

    base = run("id")
    assert compare_saved(run(None), base).summary.comparable == 1
    assert compare_saved(run(lambda hit: hit["id"]), run(lambda hit: hit["content_id"])).summary.comparable == 0
    diff = compare_saved(run("content_id"), base)
    assert diff.summary.counts == {"changed": 1} and diff.summary.pass_rate_delta is None


def test_media_identity_ignores_generated_ids_and_keeps_content_and_remote_file_ids():
    from agno.media import File, Image
    from agno.models.message import Message

    def run(**media):
        question = Message(role="user", content="Describe this", **media)
        return suite(Reader(["yes", "yes"]), Case("image", question)).run(repeat=2)

    url = "https://example.com/1.png"
    base = run(images=[Image(url=url)])
    assert run(images=[Image(url=url)]).compare(base).summary.comparable == 1
    assert run(images=[Image(url=url + "2")]).compare(base).summary.counts == {"changed": 1}
    inline = run(images=[Image(content=b"\xff\x01")])
    assert run(images=[Image(content=b"\xff\x01")]).compare(inline).summary.comparable == 1
    assert run(images=[Image(content=b"\xff\x02")]).compare(inline).summary.comparable == 0
    assert run(files=[File(id="file2")]).compare(run(files=[File(id="file1")])).summary.comparable == 0


@pytest.mark.parametrize("repeat", [1, 3])
def test_metadata_uses_first_successful_setup(repeat):
    published = []

    def setup():
        published.append(len(published) + 1)
        if repeat > 1 and len(published) == 1:
            raise RuntimeError("publish failed")

    report = run_evals(
        [suite(Reader(["yes", "yes"]))],
        repeat=repeat,
        setup=setup,
        metadata=lambda: {"corpus_revision": "current" if published else "old", "round": len(published)},
    )
    assert report.metadata == {"corpus_revision": "current", "round": 1 if repeat == 1 else 2}
    if repeat > 1:
        assert report.status == "ERROR" and report.results["docs"].aggregate["skipped"] == 1


def test_repeated_cli_announces_progress_and_fresh_sessions_before_setup(tmp_path, capsys):
    reader = Reader(["yes", "yes"])
    ev = suite(reader, Case("book/tour", "q", session_id="booking-1"))
    path = tmp_path / "repeated.json"
    messages = []
    assert (
        cli(
            ev,
            argv=["--repeat", "2", "--json-output", str(path)],
            setup=lambda: messages.append(capsys.readouterr().out),
        )
        == 0
    )
    assert "Round 1/2" in messages[0] and "Round 2/2" in messages[1]
    assert "book/tour" in messages[0] and "session_id" in messages[0]
    assert all(sid.startswith("eval-book-tour-") for _, sid in reader.calls)
    report = json.loads(path.read_text())["evaluations"]["docs"]
    assert report["aggregate"]["cases"][0]["session_remapped"]
    assert "booking-1" not in json.dumps(report)


def test_setup_presence_excludes_changed_history_but_keeps_control():
    def run(setup, answer):
        ev = suite(
            Reader([answer, answer, "yes"] * 2),
            Case("start", "hello", session_id="s", setup=setup),
            Case("next", "what is my name?", session_id="s"),
            Case("control", "other"),
        )
        return json.loads(json.dumps(ev.run(repeat=2).to_dict()))

    base = run(None, "no")
    seeded = run(lambda session_id: None, "yes")
    for before, after in ((base, seeded), (seeded, base)):
        result = compare_saved(after, before)
        assert result.summary.counts == {"changed": 2, "unchanged": 1}
        assert result.summary.pass_rate_delta == 0
    assert compare_saved(run(lambda session_id: None, "yes"), seeded).summary.comparable == 3


@pytest.mark.parametrize("setting", ["dependencies", "mock_tools", "match_on"])
def test_unverifiable_comparison_explains_exclusion_offline(setting, tmp_path, capsys):
    if setting == "match_on":
        ev = SearchEval(cases=[SearchCase("q", 1)], search=lambda q: [{"id": 1}], match_on=lambda hit: hit["id"])
    else:
        ev = suite(Reader(["yes"] * 4), Case("q", "q", **{setting: {"lookup": lambda: "yes"}}))
    paths = [tmp_path / f"{i}.json" for i in range(2)]
    for path in paths:
        path.write_text(json.dumps(ev.run(repeat=2).to_dict()))
    output = tmp_path / "diff.json"
    assert cli(ev, argv=["--compare", *map(str, paths), "--json-output", str(output)]) == 0
    result = json.loads(output.read_text())
    assert result["summary"]["counts"] == {"skipped": 1}
    assert result["summary"]["comparable"] == 0
    assert setting in result["cases"][0]["candidate"]["exclusion_reason"]
    assert setting in capsys.readouterr().out


def test_fresh_session_notice_only_names_unseeded_conversation_starts(capsys):
    ev = suite(
        Reader(["yes"] * 8),
        Case("seeded", "hello", session_id="s", setup=lambda *, session_id=None: None),
        Case("followup", "next", session_id="s"),
        Case("unseeded", "hello", session_id="s", user_id="another", setup=lambda: None),
        Case("later", "next", session_id="s", user_id="another"),
    )
    assert cli(ev, argv=["--repeat", "2"]) == 0
    notice = capsys.readouterr().out.split("Round 1/2")[0]
    assert "for unseeded." in notice and "followup" not in notice and "later" not in notice


def test_cli_shows_case_progress_during_each_round(capsys):
    progress = []

    def checkpoint():
        progress.append(capsys.readouterr().out)

    ev = suite(Reader(["yes"] * 4), Case("first", "q"), Case("next", "more", setup=checkpoint))
    search = SearchEval(id="search", cases=[SearchCase("q", 1, name="lookup")], search=lambda q: [{"id": 1}])
    assert cli([search, ev], argv=["--repeat", "2"]) == 0
    assert len(progress) == 2
    for i, text in enumerate(progress, 1):
        assert f"Round {i}/2" in text and "1/3  lookup" in text and "2/3  first" in text
