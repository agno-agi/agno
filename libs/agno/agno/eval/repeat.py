"""Combine recorded evaluation results without running a target or grading an answer again."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass, field, is_dataclass, replace
from typing import Any, Optional, Sequence, Union
from uuid import uuid4

from agno.eval._observations import _measure
from agno.eval._report import resource_id
from agno.eval.comparison import SuiteComparison, compare_saved
from agno.eval.metrics import Latency, MetricResult, RankingMetric, TermCoverage
from agno.eval.search import SearchCase, SearchEval, SearchEvalResult
from agno.eval.suite import Case, EvalSuite, SuiteResult, _input_text, _scorer_name
from agno.models.base import Model
from agno.scorer import GroundednessScorer, JudgeScorer, Scorer
from agno.scorer._model import model_identity_payload, model_prompt_payload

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


def _conversation(case: Case) -> tuple[int, Optional[str], str]:
    target = case.agent if case.agent is not None else case.team
    return id(target), case.user_id or getattr(target, "user_id", None), case.session_id or ""


def _judge_settings(model: Any) -> Any:
    if isinstance(model, Model):
        return model_identity_payload(model), model_prompt_payload(model)
    return resource_id(model)


def _settings(check: Scorer) -> Any:
    if isinstance(check, JudgeScorer):
        # Contextual judges deliberately decline digest(). Include the grading inputs in the case hash.
        settings = [
            _judge_settings(check.model),
            check.criteria,
            check.mode,
            check.threshold,
            check.reference,
            check.max_evidence_chars,
            check.use_case_criteria,
            check.instructions,
        ]
        if isinstance(check, GroundednessScorer):
            settings.extend(
                [
                    resource_id(check.knowledge),
                    check.required_terms,
                    check.require_evidence,
                    check.include_tool_results,
                    asdict(check.citations) if check.citations else None,
                ]
            )
        return settings
    digest = getattr(check, "digest", None)
    if callable(digest):
        return digest()
    if is_dataclass(check):
        return asdict(check)
    raise ValueError("scorer has no stable definition")


def _definition(case: Case, judge_model: Any) -> Optional[str]:
    """Hash comparable inputs before any hook can mutate them. Opaque checks cannot safely be paired."""
    try:
        checks = [(_scorer_name(c), type(c).__module__, type(c).__qualname__, _settings(c)) for c in case._checks]
        filters = case.knowledge_filters
        message = None
        if not isinstance(case.input, str):
            message = case.input.model_dump(include={"role", "name", "content", "images", "audio", "videos", "files"})
            for kind in ("images", "audio", "videos", "files"):
                for media in message.get(kind) or ():
                    # A remote file may be identified only by id. Other sources get a random tracking id.
                    if any(media.get(key) is not None for key in ("url", "filepath", "content", "media_reference")):
                        media.pop("id", None)
                    if media.get("filepath") is not None:
                        media["filepath"] = str(media["filepath"])
                    if isinstance(media.get("content"), bytes):
                        media["content"] = {"sha256": hashlib.sha256(media["content"]).hexdigest()}
        definition = [
            message,
            _conversation(case)[1],
            case.session_state,
            case.dependencies,
            case.metadata,
            [f.to_dict() for f in filters] if isinstance(filters, list) else filters,
            case.criteria,
            _judge_settings(case.judge_model or judge_model) if case._implicit_judge else None,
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
        # A setup hook can seed history. Keep existing hashes for cases without one.
        if case.setup is not None:
            definition.append("setup")
        data = json.dumps(definition, sort_keys=True)
    except Exception:
        # Custom checks, callbacks and live dependencies can lack a stable serializable identity.
        return None
    return hashlib.sha256(data.encode()).hexdigest()


def _case_records(selection: Sequence[Union[Case, SearchCase]], *, judge_model: Any = None) -> dict[str, Any]:
    """Remember earlier questions in a conversation without storing a caller's session id."""
    cases: dict[str, Any] = {}
    conversations: dict[tuple[int, Optional[str], str], list[list[Optional[str]]]] = {}
    for case in selection:
        if isinstance(case, Case):
            name = case.name
            question = _input_text(case)
            history = conversations.setdefault(_conversation(case), []) if case.session_id else []
            checks = _definition(case, judge_model) if not history or history[-1][1] is not None else None
            definition: Any = {"checks": checks, "history": history.copy()}
            if checks is None:
                if history and history[-1][1] is None:
                    definition["unverified"] = "Cannot verify an earlier turn"
                elif any(callable(value) for value in (case.dependencies or {}).values()):
                    definition["unverified"] = "Cannot verify callable dependencies"
                elif any(callable(value) for value in case.mock_tools.values()):
                    definition["unverified"] = "Cannot verify callable mock_tools"
            history.append([question, checks])
        else:
            name = case.name or case.query
            question = case.query
            definition = {"expected": list(case.expected), "expect_empty": case.expect_empty}
        cases[name] = dict(name=name, question=question, definition=definition, outcomes=[], reasons=[], scorers={})
        if isinstance(case, Case) and case.session_id:
            cases[name]["session_remapped"] = True
    return cases


def _aggregate(
    ev: Union[EvalSuite, SearchEval],
    selection: Sequence[Union[Case, SearchCase]],
    runs: list[Run],
    config: dict[str, Any],
    cases: dict[str, Any],
) -> RepeatedResult:
    repeat = config["repeat"]
    total = len(selection) * repeat
    keys = (c.name if isinstance(c, Case) else c.name or c.query for c in ev.cases)
    config["filtered"] = [key for key in keys if key not in cases]
    timings: dict[str, list[float]] = {}
    tools: Counter[str] = Counter()
    ranks: dict[str, set[tuple[Any, ...]]] = {}
    revisions = []
    search_revisions = []
    pages: dict[str, str] = {}
    changed_pages = False
    run_statuses = []
    failures = []
    run_errors = []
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
            if run.error and not run.error.startswith("skipped:"):
                run_errors.append({"run": index, "reason": run.error})
            if not run.error:
                # A validation catalog and the index serving queries may be versioned independently.
                search_revisions.append(run.metadata.get("corpus_revision"))
                revisions.append(run.corpus_revision or search_revisions[-1])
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
            if (
                run.results
                and all(r.skipped for r in run.results)
                and not (run.results[0].error or "").startswith("skipped:")
            ):
                run_errors.append({"run": index, "reason": run.results[0].error})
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
                    # Citations can refer to pages fetched by tools after the initial context.
                    if (check.detail or {}).get("evidence_state") == "citations":
                        for path, rev in (check.detail or {}).get("revisions", {}).items():
                            if rev is not None and pages.setdefault(path, rev) != rev:
                                changed_pages = True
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

    declared = config["corpus_revisions"]
    mixed = changed_pages or any(
        any(value != values[0] for value in values) for values in (declared, revisions, search_revisions)
    )
    if search_revisions and search_revisions[0] is not None and not mixed:
        config["search_corpus_revision"] = search_revisions[0]
    config["corpus_revision"] = declared[0] if declared and not mixed else None
    if pages:
        config["page_revisions"] = pages
    status = "FAIL" if "FAIL" in run_statuses else "PASS"
    if totals["SKIPPED"] or mixed or "ERROR" in run_statuses or "CANCELLED" in run_statuses:
        status = "ERROR"
    summary: dict[str, Any] = {
        "suite_id": ev.id,
        "corpus_changed": mixed,
        "status": status,
        "run_statuses": run_statuses,
        "run_errors": run_errors,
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
            selected_queries = [c for c in selection if isinstance(c, SearchCase)]
            for i, search_metric in enumerate(ev.metrics):
                measured = search_metric.measure(searches, i, gate=False)
                if len(searches) < total:
                    eligible = sum(search_metric.include_empty or not q.expect_empty for q in selected_queries)
                    measured = replace(measured, total=eligible * repeat)
                measurements.append(measured)
    else:
        rows = [c for r in runs if isinstance(r, SuiteResult) for c in r.results]
        # Skips and setup failures may have no retrieval observation at all. Count planned labels.
        labels = [c.retrieval for c in selection if isinstance(c, Case) and c.retrieval]
        for m in ev.metrics:
            if mixed and isinstance(m, (RankingMetric, TermCoverage)):
                continue
            measured = _measure(m, rows, gate=False)
            planned = total
            if isinstance(m, RankingMetric):
                planned = sum(bool(label.sources) for label in labels) * repeat
            elif isinstance(m, TermCoverage):
                planned = sum(bool(label.expected_terms) for label in labels) * repeat
            measurements.append(replace(measured, total=max(measured.total, planned)))
        combined = SuiteResult(results=rows)
        spend = combined.spend
        for cost in spend.values():
            cost.update(total=total, average=cost["subtotal"] / cost["count"] if cost["count"] else None)
        reported = [
            r.metrics
            for r in rows
            if r.metrics and (r.metrics.input_tokens or r.metrics.output_tokens or r.metrics.total_tokens)
        ]
        tokens = {
            "input_tokens": sum(m.input_tokens for m in reported),
            "output_tokens": sum(m.output_tokens for m in reported),
            "total_tokens": sum(m.total_tokens or m.input_tokens + m.output_tokens for m in reported),
        }
        summary.update(
            spend=spend,
            tools=dict(tools),
            token_coverage=len(reported),
            tool_calls=sum(tools.values()),
            tokens=tokens if reported else None,
        )
    return RepeatedResult(runs, config, summary, measurements)
