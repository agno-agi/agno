"""Compare two suite snapshots without importing or executing the registered suite."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict, is_dataclass
from math import ceil
from pathlib import Path
from statistics import mean, median
from typing import TYPE_CHECKING, Any, Literal, Optional, Sequence

from pydantic import BaseModel, Field

from agno.eval._report import knowledge_info, resource_id, safe_data
from agno.filters import FilterExpr
from agno.scorer._model import model_identity_payload, model_prompt_payload
from agno.scorer.base import FingerprintError
from agno.scorer.citations import CitationScorer
from agno.scorer.code import CodeScorer
from agno.scorer.judge import JudgeScorer
from agno.scorer.output import OutputScorer

if TYPE_CHECKING:
    from agno.eval.suite import Case, EvalSuite

Outcome = Literal[
    "improved",
    "regressed",
    "unchanged",
    "pending",
    "skipped",
    "error",
    "cancelled",
    "added",
    "removed",
    "filtered",
    "changed",
    "insufficient_evidence",
]


class CheckEvidence(BaseModel):
    status: str
    value: Optional[float] = None
    reason: Optional[str] = None
    model_id: Optional[str] = None
    detail: Optional[dict[str, Any]] = None


class ScorerComparison(BaseModel):
    name: str
    baseline: Optional[CheckEvidence]
    candidate: Optional[CheckEvidence]
    delta: Optional[float] = None


class CaseEvidence(BaseModel):
    status: str
    output: Optional[str] = None
    reason: Optional[str] = None
    agent_id: Optional[str] = None
    team_id: Optional[str] = None
    model_id: Optional[str] = None
    run_id: Optional[str] = None
    session_id: Optional[str] = None
    trace_id: Optional[str] = None
    tools_called: Optional[list[str]] = None
    duration_seconds: Optional[float] = None
    cost: Optional[float] = None
    target: Optional[dict[str, Any]] = None
    question: Optional[str] = None
    retrieval: dict[str, Any] = Field(default_factory=dict)
    timing: dict[str, Any] = Field(default_factory=dict)
    usage: dict[str, Any] = Field(default_factory=dict)


class CaseComparison(BaseModel):
    name: str
    outcome: Outcome
    baseline: Optional[CaseEvidence]
    candidate: Optional[CaseEvidence]
    scorers: list[ScorerComparison]
    duration_delta_seconds: Optional[float] = None
    cost_delta: Optional[float] = None
    deltas: dict[str, float] = Field(default_factory=dict)
    changes: list[str] = Field(default_factory=list)


class ComparisonSummary(BaseModel):
    status: str
    total: int
    completed: int
    baseline_total: int
    comparable: int
    baseline_passed: int
    candidate_passed: int
    pass_rate_delta: Optional[float]
    counts: dict[str, int]
    passed_both: int = 0
    paired: dict[str, dict[str, float]] = Field(default_factory=dict)
    changed_settings: list[str] = Field(default_factory=list)
    sampled: bool = False


class SuiteComparison(BaseModel):
    suite_id: str
    candidate_run_id: str
    baseline_run_id: str
    summary: ComparisonSummary
    cases: list[CaseComparison]


def _judge_model(model: Any) -> Any:
    from agno.eval.agent_as_judge import _DEFAULT_JUDGE_MODEL_ID

    if model is None:
        return _DEFAULT_JUDGE_MODEL_ID
    if isinstance(model, str):
        return model
    return [model_identity_payload(model), model_prompt_payload(model)]


def _grading(check: Any) -> Any:
    if isinstance(check, (OutputScorer, CitationScorer)):
        return asdict(check)
    if isinstance(check, JudgeScorer):
        if (
            not check.use_case_criteria
            and check.reference is None
            and not check.instructions
            and type(check) is JudgeScorer
        ):
            return check.digest()
        # Contextual judges also depend on their evidence configuration. Never
        # traverse an evaluator agent, credentials or a live knowledge store.
        reference = check.reference
        if callable(reference):
            reference = CodeScorer(reference).digest()
        citations = getattr(check, "citations", None)
        return [
            check.criteria,
            check.mode,
            check.threshold,
            _judge_model(check.model),
            check.use_case_criteria,
            check.instructions,
            check.max_evidence_chars,
            reference,
            asdict(citations) if citations else None,
            knowledge_info(getattr(check, "knowledge", None)),
            getattr(check, "required_terms", None),
            getattr(check, "require_evidence", None),
            getattr(check, "include_tool_results", None),
        ]
    if not callable(getattr(check, "digest", None)):
        raise FingerprintError("custom scorer has no digest")
    return check.digest()


def _encode(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, FilterExpr):
        return value.to_dict()
    if isinstance(value, bytes):
        return {"sha256": hashlib.sha256(value).hexdigest()}
    if isinstance(value, Path):
        return str(value)
    raise FingerprintError("no stable representation")


def _digest(value: Any) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, default=_encode)
    return "v1:" + hashlib.sha256(canonical.encode()).hexdigest()


def _fingerprint(case: Case, judge_model: Any) -> Optional[str]:
    from agno.eval.suite import _scorer_name

    try:
        question = (
            case.input
            if isinstance(case.input, str)
            else case.input.model_dump(
                exclude={
                    "id": True,
                    "created_at": True,
                    "metrics": True,
                    **{key: {"__all__": {"id"}} for key in ("images", "audio", "videos", "files")},
                },
                exclude_none=True,
            )
        )
        checks = {_scorer_name(s): [type(s).__module__, type(s).__qualname__, _grading(s)] for s in case._checks}
        if case._implicit_judge:
            checks["criteria"] = [_judge_model(case.judge_model or judge_model), case.judge_mode]
        if case.expected_tool_calls:
            checks["reliability"] = [sorted(case.expected_tool_calls), case.allow_additional_tool_calls]
        definition = [
            question,
            case.expected,
            case.criteria,
            case.judge_threshold if case.judge_mode == "numeric" else None,
            checks,
            bool(case.short_circuit),
            case.knowledge_filters,
            case.mock_tools,
            case.allow_unmocked_tools,
            case.mock_search is not None,
        ]
        if case.retrieval:
            definition.append(
                [sorted(case.retrieval.sources, key=repr), sorted(t.casefold() for t in case.retrieval.expected_terms)]
            )
        return _digest(definition)
    except (TypeError, ValueError, AttributeError, FingerprintError):
        # Running remains useful even when the grading definition cannot be proven identical.
        return None


def suite_manifest(suite: EvalSuite, selected: Sequence[Case], judge_model: Any = None) -> dict[str, Any]:
    cases = {}
    for case in selected:
        target = case.agent or case.team
        context = getattr(target, "context", None)
        source = getattr(context, "knowledge", None) or getattr(target, "knowledge", None)
        info = {
            "agent_id" if case.agent is not None else "team_id": resource_id(target),
            "model_id": resource_id(getattr(target, "model", None)),
            **knowledge_info(source),
        }
        for key in ("max_page_chars", "expand_pages", "include_previous_query", "expansion_timeout", "tool_call_limit"):
            value = getattr(context if key != "tool_call_limit" else target, key, None)
            if isinstance(value, (int, float, bool)):
                info[key] = value
        tools = getattr(target, "tools", None)
        if isinstance(tools, (list, tuple)):
            signatures = []
            for tool in tools:
                fn_map = getattr(tool, "functions", None)
                for fn in fn_map.values() if isinstance(fn_map, dict) else [tool]:
                    signatures.append(
                        [
                            getattr(fn, "name", getattr(fn, "__name__", type(fn).__name__)),
                            getattr(fn, "description", None) or getattr(fn, "__doc__", None),
                        ]
                    )
            info["tools_fingerprint"] = _digest(signatures)
        for key, config in (
            ("search", getattr(source, "page_search", None)),
            ("format", getattr(context, "search_result_format", None)),
        ):
            if isinstance(config, BaseModel):
                info[key + "_fingerprint"] = _digest(config)
        # A retry must not mix deployments. The target stays outside the grading fingerprint.
        prompt = [getattr(target, key, None) for key in ("description", "instructions", "system_message")]
        if any(part is not None for part in prompt):
            try:
                info["prompt_fingerprint"] = _digest(prompt)
            except (TypeError, ValueError, FingerprintError):
                pass  # Dynamic instructions cannot be evaluated during discovery.
        for key, value in (
            ("version", getattr(target, "_version", None)),
            ("corpus_revision", getattr(source, "corpus_revision", None)),
        ):
            if isinstance(value, (str, int)):
                info[key] = safe_data(value)
        cases[case.name] = {"fingerprint": _fingerprint(case, judge_model), "target": info}
    metrics = [{"name": type(m).__name__, "parameters": asdict(m) if is_dataclass(m) else {}} for m in suite.metrics]
    return {
        "suite_id": suite.id,
        "cases": cases,
        **({"metrics": metrics} if metrics else {}),
        "filtered": [c.name for c in suite.cases if c.name not in cases],
    }


def _evidence(row: dict[str, Any], definition: dict[str, Any], status: str) -> Optional[CaseEvidence]:
    if not row and not definition:
        return None
    if not row:
        verdict = {"RUNNING": "PENDING", "CANCELLED": "CANCELLED", "ERROR": "ERROR"}.get(status, "UNKNOWN")
    elif row.get("skipped"):
        verdict = "SKIPPED"
    elif row.get("cancelled"):
        verdict = "CANCELLED"
    elif row.get("error") or row.get("timed_out"):
        verdict = "ERROR"
    elif isinstance(row.get("passed"), bool):
        verdict = "PASS" if row["passed"] else "FAIL"
    else:
        verdict = "UNKNOWN"
    failed_reason = next(
        (s["reason"] for s in row.get("scorers", []) if s.get("status") == "FAIL" and s.get("reason")), None
    )
    return CaseEvidence.model_validate(
        {
            **row,
            "status": verdict,
            "target": definition.get("target"),
            "reason": row.get("error") or failed_reason or row.get("score_reason") or row.get("judge_reason"),
            "cost": (row.get("usage") or {}).get("reader_cost"),
        }
    )


def _checks(row: dict[str, Any]) -> dict[str, CheckEvidence]:
    return {item["name"]: CheckEvidence.model_validate(item) for item in row.get("scorers", [])}


def _delta(before: Optional[float], after: Optional[float]) -> Optional[float]:
    return after - before if before is not None and after is not None else None


def _outcome(
    name: str,
    left: Optional[CaseEvidence],
    right: Optional[CaseEvidence],
    base: dict[str, Any],
    current: dict[str, Any],
) -> Outcome:
    if not base or not current:
        return "insufficient_evidence"
    if name in base.get("filtered", []) or name in current.get("filtered", []):
        return "filtered"
    if right and right.status == "PENDING":
        return "pending"
    if left is None:
        return "added"
    if right is None:
        return "removed"
    for side in (right, left):
        if side.status == "SKIPPED":
            return "skipped"
        if side.status == "CANCELLED":
            return "cancelled"
        if side.status == "ERROR":
            return "error"
        if side.status == "UNKNOWN":
            return "insufficient_evidence"
    a, b = (m["cases"].get(name, {}).get("fingerprint") for m in (base, current))
    if not a or not b or not a.startswith("v1:") or not b.startswith("v1:"):
        return "insufficient_evidence"
    if a != b:
        return "changed"
    if left.status == right.status:
        return "unchanged"
    return "improved" if right.status == "PASS" else "regressed"


def _paired_values(row: CaseEvidence, include_time: bool) -> dict[str, float]:
    values = {
        k: v
        for k, v in row.usage.items()
        if k in ("reader_cost", "judge_cost", "total_cost", "tool_calls") and v is not None
    }
    if include_time and row.timing.get("complete"):
        for k in ("first_text_ms", "completion_ms", "retrieval_ms", "first_request_ms", "last_text_ms"):
            if row.timing.get(k) is not None:
                values[k] = row.timing[k]
    if row.retrieval.get("state") == "observed":
        rank = row.retrieval.get("first_rank")
        if row.retrieval.get("sources"):
            values["reciprocal_rank"] = 1 / rank if rank else 0
            values["source_found"] = float(bool(rank))
        if row.retrieval.get("expected_terms") and row.retrieval.get("missing_terms") is not None:
            values["term_coverage"] = float(not row.retrieval["missing_terms"])
    return values


def _paired_summary(pairs: dict[str, list[tuple[float, float]]]) -> dict[str, dict[str, float]]:
    report = {}
    for key, samples in pairs.items():
        left, right = zip(*samples)
        changes = [b - a for a, b in samples]
        reduce = median if key.endswith("_ms") else mean
        summary = {
            "count": len(samples),
            "baseline": reduce(left),
            "candidate": reduce(right),
            "delta": reduce(changes),
        }
        if key.endswith("_ms"):
            i = ceil(0.95 * len(samples)) - 1
            summary.update(baseline_p95=sorted(left)[i], candidate_p95=sorted(right)[i], delta_p95=sorted(changes)[i])
        report[key] = summary
    return report


def compare_runs(
    candidate_id: str,
    candidate: dict[str, Any],
    baseline_id: str,
    baseline: dict[str, Any],
    *,
    suite_id: Optional[str] = None,
) -> SuiteComparison:
    """The sole comparison path for in-memory results and persisted AgentOS records."""
    current, base = (data.get("manifest") or {} for data in (candidate, baseline))
    suite_id = suite_id or current.get("suite_id")
    if not suite_id or any(m and m.get("suite_id") != suite_id for m in (base, current)):
        raise ValueError("comparison requires runs of the same suite")
    if candidate_id == baseline_id:
        raise ValueError("select two distinct suite runs")
    if baseline["summary"]["status"] not in ("PASS", "FAIL", "SAMPLE", "DIAGNOSTIC"):
        raise ValueError("baseline must be completed")
    before, after = ({r["name"]: r for r in data.get("cases", [])} for data in (baseline, candidate))
    old, new = base.get("cases", {}), current.get("cases", {})
    summary = candidate["summary"]
    rows = []
    comparable = passed_before = passed_after = passed_both = 0
    pairs: dict[str, list[tuple[float, float]]] = {}
    settings = set()
    if current.get("metrics") != base.get("metrics"):
        settings.add("metrics")
    for name in dict.fromkeys([*new, *after, *old, *before]):
        a, b = before.get(name, {}), after.get(name, {})
        left = _evidence(a, old.get(name, {}), baseline["summary"]["status"])
        right = _evidence(b, new.get(name, {}), summary["status"])
        outcome = _outcome(name, left, right, base, current)
        pair = CaseComparison(name=name, baseline=left, candidate=right, outcome=outcome, scorers=[])
        matched = outcome in ("improved", "regressed", "unchanged")
        if matched and left and right:
            comparable += 1
            passed_before += int(left.status == "PASS")
            passed_after += int(right.status == "PASS")
            pair.duration_delta_seconds = _delta(left.duration_seconds, right.duration_seconds)
            pair.cost_delta = _delta(left.cost, right.cost)
            passed = left.status == right.status == "PASS"
            passed_both += int(passed)
            xvals, yvals = _paired_values(left, passed), _paired_values(right, passed)
            for key in sorted(xvals.keys() & yvals.keys()):
                pairs.setdefault(key, []).append((xvals[key], yvals[key]))
                pair.deltas[key] = yvals[key] - xvals[key]
        if left and right:
            old_target, new_target = left.target or {}, right.target or {}
            for key in sorted(old_target.keys() | new_target.keys()):
                if old_target.get(key) != new_target.get(key):
                    settings.add(key)
                    pair.changes.append(key)
            if outcome == "changed":
                pair.changes.append("case_definition")
            for key in ("state", "ranked", "pages", "missing_terms", "recovered_by", "truncated", "partial"):
                if left.retrieval.get(key) != right.retrieval.get(key):
                    pair.changes.append(key)
        first, second = _checks(a), _checks(b)
        for key in sorted(first.keys() | second.keys()):
            x, y = first.get(key), second.get(key)
            delta = None
            if matched and x and y and x.status in ("PASS", "FAIL") and y.status in ("PASS", "FAIL"):
                delta = _delta(x.value, y.value)
            pair.scorers.append(ScorerComparison(name=key, baseline=x, candidate=y, delta=delta))
        rows.append(pair)
    rows.sort(key=lambda row: (row.outcome != "regressed", row.name))
    return SuiteComparison(
        suite_id=suite_id,
        candidate_run_id=candidate_id,
        baseline_run_id=baseline_id,
        summary=ComparisonSummary(
            status=summary["status"],
            total=summary["total"],
            completed=sum(not r.get("skipped") for r in after.values()),
            baseline_total=baseline["summary"]["total"],
            comparable=comparable,
            baseline_passed=passed_before,
            candidate_passed=passed_after,
            pass_rate_delta=(passed_after - passed_before) / comparable if comparable else None,
            counts=dict(Counter(row.outcome for row in rows)),
            passed_both=passed_both,
            paired=_paired_summary(pairs),
            changed_settings=sorted(settings),
            sampled=bool(candidate.get("sampled") or baseline.get("sampled")),
        ),
        cases=rows,
    )


def _search_snapshot(data: dict[str, Any]) -> dict[str, Any]:
    """Align standalone searches using their first relevant rank and normalized labels."""
    cases = []
    definitions = {}
    for row in data["results"]:
        name = row.get("name") or row["query"]
        if name in definitions:
            raise ValueError(f"ambiguous search case identity: {name}")
        rank = row["first_rank"]
        definitions[name] = {
            "fingerprint": _digest([row["query"], sorted(row["expected"], key=repr), row["expect_empty"]]),
            "target": {
                "corpus_revision": data.get("corpus_revision"),
                **{
                    k: data["configuration"].get(k)
                    for k in ("match_on", "deduplicate", "search_backend", "embedding_model", "knowledge_id")
                },
            },
        }
        cases.append(
            {
                "name": name,
                "question": row["query"],
                "passed": not row["ranked"] if row["expect_empty"] else bool(rank),
                "error": row.get("error"),
                "retrieval": {
                    "ranked": row["ranked"],
                    "state": "observed",
                    "first_rank": rank,
                    "sources": row["expected"],
                },
                "timing": {"complete": True, "retrieval_ms": row["latency_ms"]},
            }
        )
    return {
        "id": data.get("run_id") or _digest(data),
        "manifest": {
            "suite_id": data["id"],
            "metrics": [{k: m.get(k) for k in ("name", "parameters")} for m in data.get("measurements", [])],
            "cases": definitions,
            "filtered": data["configuration"].get("filtered", []),
        },
        "summary": {"total": len(cases), "status": data["status"]},
        "sampled": data["sampled"],
        "cases": cases,
    }


def compare_saved(
    candidate: dict[str, Any], baseline: dict[str, Any], *, suite_id: Optional[str] = None
) -> SuiteComparison:
    """Compare saved JSON including grouped CLI reports. Never resolve a live suite."""

    def snapshot(data: dict[str, Any]) -> dict[str, Any]:
        if "evaluations" in data:
            reports = data["evaluations"]
            if suite_id is None and len(reports) != 1:
                raise ValueError("select one evaluation with --suite")
            data = reports[suite_id] if suite_id else next(iter(reports.values()))
        if data.get("configuration", {}).get("type") == "SearchEval":
            return _search_snapshot(data)
        return data

    current, previous = snapshot(candidate), snapshot(baseline)
    return compare_runs(
        current.get("id") or _digest(current),
        current,
        previous.get("id") or _digest(previous),
        previous,
        suite_id=suite_id,
    )
