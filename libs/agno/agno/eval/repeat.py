"""Combine recorded evaluation results without running a target or grading an answer again."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass, field, is_dataclass
from typing import Any, Optional, Sequence, Union
from uuid import uuid4

from agno.eval._observations import _measure
from agno.eval._report import resource_id
from agno.eval.comparison import SuiteComparison, compare_saved
from agno.eval.metrics import Latency, MetricResult, RankingMetric, TermCoverage
from agno.eval.search import SearchCase, SearchEval, SearchEvalResult
from agno.eval.suite import Case, EvalSuite, SuiteResult, _input_text, _scorer_name

Run = Union[SuiteResult, SearchEvalResult]


@dataclass
class RepeatedResult:
    """One evaluation's ordered runs and reliability summary, including unexecuted slots."""

    runs: list[Run]
    configuration: dict[str, Any]
    aggregate: dict[str, Any]
    measurements: list[MetricResult]
    id: str = field(default_factory=lambda: str(uuid4()))

    @property
    def status(self) -> str:
        return self.aggregate["status"]

    @property
    def total(self) -> int:
        return self.aggregate["executions"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "configuration": self.configuration,
            "status": self.status,
            "runs": [run.to_dict() for run in self.runs],
            "aggregate": {**self.aggregate, "measurements": [asdict(m) for m in self.measurements]},
        }

    def compare(self, baseline: RepeatedResult) -> SuiteComparison:
        """Compare per-case rates on matching recorded questions."""
        return compare_saved(self.to_dict(), baseline.to_dict())


def _definition(case: Case) -> Optional[str]:
    """Keep expected answers and grader instructions out of the report."""
    checks = []
    for check in case._checks:
        digest = getattr(check, "digest", None)
        try:
            settings = digest() if callable(digest) else asdict(check) if is_dataclass(check) else None
        except Exception:
            # Source may be unavailable for a dynamically defined CodeScorer.
            settings = None
        checks.append((_scorer_name(check), type(check).__qualname__, settings))
    definition = [
        case.criteria,
        resource_id(case.judge_model),
        case.judge_mode,
        case.judge_threshold,
        case.expected_tool_calls,
        case.allow_additional_tool_calls,
        case.expected,
        dict(case.mock_tools),
        case.allow_unmocked_tools,
        case.mock_search is not None,
        case.short_circuit,
        checks,
        asdict(case.retrieval) if case.retrieval else None,
    ]
    try:
        data = json.dumps(definition, sort_keys=True)
    except (TypeError, ValueError):
        # An opaque expectation cannot safely be paired across reports.
        return None
    return hashlib.sha256(data.encode()).hexdigest()


def _case_records(selection: Sequence[Union[Case, SearchCase]]) -> dict[str, Any]:
    """Remember earlier questions in a conversation without storing a caller's session id."""
    cases: dict[str, Any] = {}
    conversations: dict[str, list[str]] = {}
    for case in selection:
        if isinstance(case, Case):
            name = case.name
            question = _input_text(case)
            history = conversations.setdefault(case.session_id, []) if case.session_id else []
            definition: Any = {"checks": _definition(case), "history": history.copy()}
            history.append(question)
        else:
            name = case.name or case.query
            question = case.query
            definition = {"expected": list(case.expected), "expect_empty": case.expect_empty}
        cases[name] = dict(name=name, question=question, definition=definition, outcomes=[], reasons=[], scorers={})
    return cases


def _aggregate(
    ev: Union[EvalSuite, SearchEval],
    selection: Sequence[Union[Case, SearchCase]],
    runs: list[Run],
    config: dict[str, Any],
) -> RepeatedResult:
    repeat = config["repeat"]
    total = len(selection) * repeat
    cases = _case_records(selection)
    keys = (c.name if isinstance(c, Case) else c.name or c.query for c in ev.cases)
    config["filtered"] = [key for key in keys if key not in cases]
    timings: dict[str, list[float]] = {}
    tools: Counter[str] = Counter()
    ranks: dict[str, set[tuple[Any, ...]]] = {}
    revisions = []
    pages: dict[str, str] = {}
    changed_pages = False
    run_statuses = []
    failures = []
    incomplete = 0
    for index, run in enumerate(runs, 1):
        status = run.status
        if (
            isinstance(run, SuiteResult)
            and status != "CANCELLED"
            and any(r.error or r.timed_out or r.skipped for r in run.results)
        ):
            status = "ERROR"
        run_statuses.append(status)
        for metric in run.measurements:
            if metric.passed is False:
                failures.append({"run": index, **asdict(metric)})
        if isinstance(run, SearchEvalResult):
            if not run.error:
                revisions.append(run.corpus_revision or run.metadata.get("corpus_revision"))
            for query in run.results:
                name = query.name or query.query
                hit = not query.ranked if query.expect_empty else query.first_rank is not None
                cases[name]["outcomes"].append("ERROR" if query.error else "PASS" if hit else "FAIL")
                if not query.error:
                    timings.setdefault("retrieval_ms", []).append(query.latency_ms)
                    ranks.setdefault(name, set()).add(tuple(query.ranked))
                if query.error or not hit:
                    cases[name]["reasons"].append(
                        {
                            "run": index,
                            "reason": query.error or ("expected empty" if query.expect_empty else "no expected hit"),
                        }
                    )
            if run.error:
                for item in cases.values():
                    item["outcomes"].append("SKIPPED")
                    item["reasons"].append({"run": index, "reason": run.error})
        else:
            incomplete += run.incomplete
            for row in run.results:
                item = cases[row.name]
                outcome = (
                    "SKIPPED"
                    if row.skipped
                    else "ERROR"
                    if row.error or row.cancelled or row.timed_out
                    else "PASS"
                    if row.passed
                    else "FAIL"
                )
                item["outcomes"].append(outcome)
                if row.error:
                    item["reasons"].append({"run": index, "reason": row.error})
                for check in row.scorer_results:
                    counts = item["scorers"].setdefault(check.name, {})
                    counts[check.status] = counts.get(check.status, 0) + 1
                    if check.status in ("FAIL", "ERROR"):
                        item["reasons"].append(
                            {"run": index, "scorer": check.name, "reason": check.reason or check.status}
                        )
                tools.update(row.tools_called)
                if row.timing.get("complete"):
                    for key in ("first_text_ms", "completion_ms", "retrieval_ms"):
                        if row.timing.get(key) is not None:
                            timings.setdefault(key, []).append(row.timing[key])
                if row.retrieval.get("state") == "observed":
                    ranks.setdefault(row.name, set()).add(tuple(row.retrieval["ranked"]))
                    for page in row.retrieval.get("pages", []):
                        revision = page.get("revision")
                        if revision is not None and pages.setdefault(page["path"], revision) != revision:
                            changed_pages = True

    totals: Counter[str] = Counter()
    for item in cases.values():
        outcomes = item["outcomes"]
        outcomes.extend(["SKIPPED"] * (repeat - len(outcomes)))
        counts = Counter(outcomes)
        totals.update(counts)
        item["pass_rate"] = counts["PASS"] / repeat
        item["classification"] = (
            "always_passed"
            if counts["PASS"] == repeat
            else "always_failed"
            if counts["FAIL"] == repeat
            else "inconsistent"
            if counts["PASS"] and counts["FAIL"]
            else "incomplete"
        )

    mixed = changed_pages or any(revision != revisions[0] for revision in revisions)
    if pages:
        config["page_revisions"] = pages
    status = "FAIL" if "FAIL" in run_statuses else "PASS"
    if mixed or "ERROR" in run_statuses or "CANCELLED" in run_statuses:
        status = "ERROR"
    summary: dict[str, Any] = {
        "suite_id": ev.id,
        "corpus_changed": mixed,
        "status": status,
        "run_statuses": run_statuses,
        "total_cases": len(cases),
        "executions": total,
        "attempted": total - totals["SKIPPED"],
        "passed": totals["PASS"],
        "failed": totals["FAIL"],
        "errors": totals["ERROR"],
        "skipped": totals["SKIPPED"],
        "incomplete_streams": incomplete,
        "pass_rate": totals["PASS"] / total,
        "cases": list(cases.values()),
        "sampled": runs[0].sampled,
        "metric_failures": failures,
        "varying_rankings": [k for k, v in ranks.items() if len(v) > 1],
        "latency": {
            key: {"count": len(values), "p50": Latency(50).aggregate(values), "p95": Latency(95).aggregate(values)}
            for key, values in timings.items()
        },
    }
    measurements = []
    if isinstance(ev, SearchEval):
        summary["corpus_revisions"] = revisions
        if mixed:
            config["corpus_revision"] = None
        elif revisions and revisions[0] is not None:
            config["corpus_revision"] = revisions[0]
        searches = [q for r in runs if isinstance(r, SearchEvalResult) for q in r.results]
        if not mixed and searches:
            measurements = [m.measure(searches, i, gate=False) for i, m in enumerate(ev.metrics)]
    else:
        rows = [c for r in runs if isinstance(r, SuiteResult) for c in r.results]
        measurements = [
            _measure(m, rows, gate=False)
            for m in ev.metrics
            if not mixed or not isinstance(m, (RankingMetric, TermCoverage))
        ]
        combined = SuiteResult(results=rows)
        spend = combined.spend
        for cost in spend.values():
            cost.update(total=total, average=cost["subtotal"] / cost["count"] if cost["count"] else None)
        metrics = combined.metrics
        summary.update(
            spend=spend,
            tools=dict(tools),
            token_coverage=sum(row.metrics is not None for row in rows),
            tool_calls=sum(tools.values()),
            tokens={key: getattr(metrics, key) for key in ("input_tokens", "output_tokens", "total_tokens")}
            if metrics
            else None,
        )
    return RepeatedResult(runs, config, summary, measurements)
