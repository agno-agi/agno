"""Compare two suite snapshots without importing or executing the registered suite."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Optional, Sequence

from pydantic import BaseModel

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


class CaseComparison(BaseModel):
    name: str
    outcome: Outcome
    baseline: Optional[CaseEvidence]
    candidate: Optional[CaseEvidence]
    scorers: list[ScorerComparison]
    duration_delta_seconds: Optional[float] = None
    cost_delta: Optional[float] = None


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
        return _digest(definition)
    except (TypeError, ValueError, AttributeError, FingerprintError):
        # Running remains useful even when the grading definition cannot be proven identical.
        return None


def suite_manifest(suite: EvalSuite, selected: Sequence[Case], judge_model: Any = None) -> dict[str, Any]:
    cases = {}
    for case in selected:
        target = case.agent or case.team
        source = getattr(target, "knowledge", None)
        info = {
            "agent_id" if case.agent is not None else "team_id": resource_id(target),
            "model_id": resource_id(getattr(target, "model", None)),
            **knowledge_info(source),
        }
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
    return {"suite_id": suite.id, "cases": cases, "filtered": [c.name for c in suite.cases if c.name not in cases]}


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
            "cost": (row.get("metrics") or {}).get("cost"),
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
    if baseline["summary"]["status"] not in ("PASS", "FAIL"):
        raise ValueError("baseline must be completed")
    before, after = ({r["name"]: r for r in data.get("cases", [])} for data in (baseline, candidate))
    old, new = base.get("cases", {}), current.get("cases", {})
    summary = candidate["summary"]
    rows = []
    comparable = passed_before = passed_after = 0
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
        ),
        cases=rows,
    )
