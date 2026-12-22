"""Snapshots from deterministic streams, no network, embeddings or paid judges."""

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agno.eval import Case, EvalSuite, RetrievalExpectation, SearchCase, SearchEval, cli, run_evals
from agno.eval.comparison import compare_saved
from agno.eval.metrics import MRR, CompletionTime, Cost, FirstText, HitRate, TermCoverage, ToolCalls
from agno.knowledge.page import EvidencePage, PageEvidence
from agno.knowledge.page.context import _observation
from agno.metrics import ModelMetrics, RunMetrics
from agno.models.message import Message
from agno.models.response import ToolExecution
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.scorer import GroundednessScorer, OutputScorer
from agno.scorer.judge import BinaryJudgeResponse

LABELS = RetrievalExpectation(sources=["/other", "/guide"], expected_terms=["A_TERM", "B_TERM"])
QUESTION = Case("guide", "Help", retrieval=LABELS, tags=["one", "two", "one"])
METRICS = [HitRate(2), MRR(10), TermCoverage(), FirstText(50), CompletionTime(), ToolCalls(), Cost()]


class Reader:
    id = "reader"

    def __init__(self, *, text="ok", completion=True, evidence="hit", team=False):
        self.text, self.completion, self.evidence, self.team = text, completion, evidence, team
        self.calls = 0

    async def arun(self, **kwargs):
        assert kwargs["stream"] and kwargs["stream_events"] and kwargs["yield_run_output"]
        self.calls += 1
        run_id = kwargs["session_id"]
        prefix = "Team" if self.team else ""

        def event(name, text=None):
            return SimpleNamespace(run_id=run_id, event=prefix + name, content=text)

        yield event("RunStarted")
        if self.evidence != "none":
            observed = _observation(SimpleNamespace(run_id=run_id))
            pages = tuple(
                EvidencePage(p, "https://example.org" + p, "Page", "r1", "a_term private-body")
                for p in ("/intro", "/intro", "/guide")
            )
            observed.evidence = PageEvidence(
                pages=pages if self.evidence in ("hit", "hidden") else (),
                error="offline" if self.evidence == "error" else None,
            )
            observed.rendered = "a_term" if self.evidence == "hit" else ""
            observed.duration_ms = 20
        await asyncio.sleep(0)
        yield event("ModelRequestStarted")
        yield SimpleNamespace(event=prefix + "ModelRequestCompleted", time_to_first_token=0.012, run_id=run_id)
        yield event("ReasoningContentDelta", "ignore")
        yield SimpleNamespace(event=prefix + "RunContent", run_id="child", content="ignore")
        yield event("ToolCallStarted", "ignore")
        yield event("RunContent", " ")
        yield event("ModelRequestStarted")
        yield event("RunContent", self.text)
        yield event("FollowupsCompleted", "ignore")
        if self.completion:
            yield event("RunCompleted")
        yield RunOutput(
            run_id=run_id,
            status=RunStatus.completed,
            content="ok",
            tools=[ToolExecution(tool_name="read", result="b_term")],
            metrics=RunMetrics(
                time_to_first_token=0.01,
                cost=0.03,
                details={
                    "model": [ModelMetrics(id="reader", provider="test", cost=0.02)],
                    "followup_model": [ModelMetrics(id="extra", provider="test", cost=0.01)],
                },
            ),
        )


def suite(reader, metrics=METRICS):
    return EvalSuite(
        "test",
        [QUESTION],
        scorers=[OutputScorer(required=["ok"])],
        metrics=metrics,
        **{"team" if reader.team else "agent": reader},
    )


def test_projection_and_tags():
    unlabelled = Case("other", "q", criteria="helpful")
    projected = SearchCase.from_cases([unlabelled, QUESTION])
    assert projected == (SearchCase("Help", ["/other", "/guide"], name="guide", tags=["one", "two"]),)
    with pytest.raises(ValueError, match="no cases"):
        SearchCase.from_cases([unlabelled])
    with pytest.raises(TypeError, match="guide"):
        SearchCase.from_cases([replace(QUESTION, input=Message(role="user", content="file"))])
    for invalid in ("any", [""], [" "]):
        with pytest.raises((ValueError, TypeError)):
            replace(QUESTION, tags=invalid)
    assert QUESTION.expected is None


@pytest.mark.parametrize("team", [False, True])
def test_observes_one_root_stream(monkeypatch, team):
    reader = Reader(team=team)
    times = iter([0, 0.01, 0.05, 0.06, 0.10, 0.12, 0.17])
    monkeypatch.setattr("agno.eval._observations.perf_counter", lambda: next(times))
    result = suite(reader).run()
    assert result.status == "PASS" and reader.calls == 1
    row = result.results[0]
    assert row.retrieval["first_rank"] == 2 and row.retrieval["missing_terms"] == ["B_TERM"]
    assert row.retrieval["recovered_by"] == {"B_TERM": "read"}
    assert row.usage["reader_cost"] == 0.03 and row.usage["followup_cost"] == 0.01 and row.usage["answer_cost"] == 0.02
    assert [m.value for m in result.measurements] == [1, 0.5, 0, 120, 170, 1, 0.03]
    assert row.timing["first_request_ms"] == 50 and row.timing["model_requests"] == 2
    assert row.timing["last_text_ms"] == 120 and row.timing["provider_ttft_ms"] == 12
    assert row.timing["run_ttft_ms"] == 10
    assert result.spend["reader_cost"]["subtotal"] == 0.03
    assert result.by_tag["one"] == result.by_tag["two"]
    assert "private-body" not in json.dumps(result.to_dict())
    assert _observation(SimpleNamespace(run_id=row.run_id)) is None


@pytest.mark.parametrize("reader", [Reader(text=" "), Reader(completion=False)])
def test_incomplete_keeps_grade_but_cannot_pass(reader):
    report = suite(reader).run()
    assert report.status == "FAIL" and report.passed == 1 and report.incomplete == 1
    assert report.measurements[3].count == 0
    assert suite(reader, []).run().status == "PASS"


@pytest.mark.parametrize(
    "mode,state,missing",
    [
        ("none", "unobserved", None),
        ("empty", "observed", ["A_TERM", "B_TERM"]),
        ("error", "error", None),
        ("hidden", "observed", ["A_TERM", "B_TERM"]),
    ],
)
def test_diagnostics_and_explicit_gates(mode, state, missing):
    reader = Reader(evidence=mode)
    report = suite(reader).run()
    assert report.status == "PASS"
    assert report.results[0].retrieval["state"] == state
    assert report.results[0].retrieval["missing_terms"] == missing
    assert suite(reader, [TermCoverage(min_score=1)]).run().status == "FAIL"
    assert suite(reader, [FirstText(95, max_ms=0)]).run().status == "FAIL"


@pytest.mark.asyncio
async def test_concurrent_evidence_and_one_judge():
    judge = GroundednessScorer(model="openai:gpt-6.1-terra", reference="independent reference")
    call = AsyncMock(
        return_value=SimpleNamespace(
            content=BinaryJudgeResponse(passed=True, reason="ok"), metrics=RunMetrics(cost=0.04)
        )
    )
    judge._evaluator = SimpleNamespace(arun=call)
    checked = replace(suite(Reader()), scorers=[judge], cases=[replace(QUESTION, criteria="be helpful")])
    left, right = await asyncio.gather(checked.arun(), suite(Reader(evidence="error")).arun())
    assert right.results[0].retrieval["state"] == "error"
    assert left.results[0].retrieval["first_rank"] == 2
    call.assert_awaited_once()
    assert "/guide" not in call.await_args.args[0] and "A_TERM" not in call.await_args.args[0]
    assert left.results[0].usage["total_cost"] == pytest.approx(0.07)
    call.return_value.metrics.cost = 0.10
    pair = (await checked.arun()).compare(left).cases[0]
    assert pair.cost_delta == 0 and pair.deltas["judge_cost"] == pytest.approx(0.06)


def test_samples_defaults_and_saved_comparison(tmp_path, capsys):
    reader = Reader()
    answers = suite(reader)
    search = SearchEval(search=lambda q: [{"id": 1}], cases=[SearchCase("q", 1, tags=["lookup"])])
    group = [search, answers]
    assert run_evals(group, tag="one").status == "SAMPLE"
    assert cli(group, default_suites=["search"], argv=[]) == 0
    assert reader.calls == 1
    assert cli(group, default_suites=["search"], argv=["--suite", "test", "--tag", "missing"]) == 2
    assert cli(group, default_suites=["search"], argv=["--suite", "test"]) == 0
    assert reader.calls == 2
    before = answers.run()
    after = answers.run(agent=Reader(evidence="empty"))
    assert after.compare(before).summary.paired["source_found"]["delta"] == -1
    a, b = (tmp_path / "a", tmp_path / "b")
    a.write_text(json.dumps(before.to_dict()))
    b.write_text(json.dumps(after.to_dict()))
    assert cli(group, argv=["--compare", str(a), str(b)]) == 0
    assert reader.calls == 3
    assert search.run().compare(search.run(gate=False)).summary.comparable == 1
    assert cli(group, argv=["--compare", str(a), str(b), "-v"]) == 0
    assert cli(answers, argv=["--name", "guide", "-v"]) == 0
    terminal = capsys.readouterr().out
    for label in ("Provider TTFT", "First text", "Paired Δ", "Missing", "Recovered", "Judge", "SAMPLE"):
        assert label in terminal
    assert compare_saved(after.to_dict(), before.to_dict()) == after.compare(before)
    changed = replace(answers, cases=[replace(QUESTION, retrieval=RetrievalExpectation(["/new"]))]).run()
    assert changed.compare(before).summary.counts == {"changed": 1}
    assert not changed.compare(before).summary.paired
    failed = answers.run(agent=Reader(completion=False))
    assert "first_text_ms" not in failed.compare(before).summary.paired
    assert failed.results[0].timing["first_text_ms"] is not None


def test_unknown_cost_and_untagged_totals():
    from tests.unit.eval.test_suite import StubAgent

    agent = StubAgent(output=RunOutput(content="ok", status=RunStatus.completed, metrics=RunMetrics(total_tokens=8)))
    report = EvalSuite(
        "cost", [QUESTION, Case("other", "q")], agent=agent, scorers=[OutputScorer()], metrics=[Cost()]
    ).run()
    assert report.total == 2 and report.measurements[0].value is None
    assert report.by_tag["one"][0].total == 1 and report.measurements[0].total == 2
    assert report.results[0].usage["total_cost"] is None
    assert report.spend["total_cost"] == {"subtotal": None, "count": 0, "total": 2}


def test_partial_reader_cost_is_unknown():
    from tests.unit.eval.test_suite import StubAgent

    output = RunOutput(
        content="ok",
        status=RunStatus.completed,
        metrics=RunMetrics(cost=0.02),
        messages=[Message(role="assistant", content="ok", metrics={"total_tokens": 10})],
    )
    report = EvalSuite(
        "cost", [QUESTION], agent=StubAgent(output=output), scorers=[OutputScorer()], metrics=[Cost(max_cost=0.03)]
    ).run()
    assert report.failed == 0 and report.status == "FAIL"
    assert report.measurements[0].count == 0
