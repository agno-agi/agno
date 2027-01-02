"""Compare two suite snapshots without importing or executing the registered suite."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, is_dataclass
from statistics import mean, median
from typing import TYPE_CHECKING, Any, Literal, Optional, Sequence

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

if TYPE_CHECKING:
    from agno.eval.suite import Case, EvalSuite

Outcome = Literal["improved", "regressed", "unchanged", "changed", "pending", "skipped", "error", "added", "removed"]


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
    question: Optional[str] = None
    pass_rate: Optional[float] = None
    exclusion_reason: Optional[str] = None
    retrieval: dict[str, Any] = Field(default_factory=dict)
    timing: dict[str, Any] = Field(default_factory=dict)
    usage: dict[str, Any] = Field(default_factory=dict)

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler):  # type: ignore[no-untyped-def]
        # Keep single-run JSON unchanged across Pydantic versions. Omit the return type to preserve OpenAPI fields.
        data = handler(self)
        if self.pass_rate is None:
            data.pop("pass_rate", None)
        if self.exclusion_reason is None:
            data.pop("exclusion_reason", None)
        return data


class CaseComparison(BaseModel):
    name: str
    outcome: Outcome
    baseline: Optional[CaseEvidence]
    candidate: Optional[CaseEvidence]
    scorers: list[ScorerComparison]
    deltas: dict[str, float] = Field(default_factory=dict)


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
    sampled: bool = False


class SuiteComparison(BaseModel):
    suite_id: str
    candidate_run_id: str
    baseline_run_id: str
    summary: ComparisonSummary
    cases: list[CaseComparison]
    baseline_target: Optional[dict[str, Any]] = None
    candidate_target: Optional[dict[str, Any]] = None


def suite_manifest(suite: EvalSuite, selected: Sequence[Case]) -> dict[str, Any]:
    """The suite, its selected case names and its metrics, so a saved report can be compared later."""
    metrics = [{"name": type(m).__name__, "parameters": asdict(m) if is_dataclass(m) else {}} for m in suite.metrics]
    names = {case.name for case in selected}
    return {
        "suite_id": suite.id,
        "cases": [case.name for case in selected],
        **({"metrics": metrics} if metrics else {}),
        "filtered": [c.name for c in suite.cases if c.name not in names],
    }


def _evidence(row: dict[str, Any], status: str) -> CaseEvidence:
    if not row:
        verdict = {"RUNNING": "PENDING", "CANCELLED": "SKIPPED"}.get(status, "ERROR")
    elif row.get("skipped") or row.get("cancelled"):
        verdict = "SKIPPED"
    elif row.get("error") or row.get("timed_out") or not isinstance(row.get("passed"), bool):
        verdict = "ERROR"
    else:
        verdict = "PASS" if row["passed"] else "FAIL"
    failed_reason = next(
        (s["reason"] for s in row.get("scorers", []) if s.get("status") == "FAIL" and s.get("reason")), None
    )
    return CaseEvidence.model_validate(
        {
            **row,
            "status": verdict,
            "reason": row.get("error") or failed_reason or row.get("score_reason") or row.get("judge_reason"),
        }
    )


def _checks(row: dict[str, Any]) -> dict[str, CheckEvidence]:
    return {item["name"]: CheckEvidence.model_validate(item) for item in row.get("scorers", [])}


def _delta(before: Optional[float], after: Optional[float]) -> Optional[float]:
    return after - before if before is not None and after is not None else None


def _outcome(left: Optional[CaseEvidence], right: Optional[CaseEvidence]) -> Outcome:
    if right is not None and right.status == "PENDING":
        return "pending"
    if left is None:
        return "added"
    if right is None:
        return "removed"
    if "SKIPPED" in (left.status, right.status):
        return "skipped"
    if "ERROR" in (left.status, right.status):
        return "error"
    if left.pass_rate is not None and right.pass_rate is not None and left.pass_rate != right.pass_rate:
        return "improved" if right.pass_rate > left.pass_rate else "regressed"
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
        for k in ("first_text_ms", "completion_ms", "retrieval_ms"):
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
        reduce = median if key.endswith("_ms") else mean
        report[key] = {
            "count": len(samples),
            "baseline": reduce(left),
            "candidate": reduce(right),
            "delta": reduce([b - a for a, b in samples]),
        }
    return report


def _check_comparison_sessions(baseline: dict[str, Any], candidate: dict[str, Any]) -> None:
    """Check the sessions actually used after middleware overrides, including partial runs."""

    def sessions(run: dict[str, Any]) -> dict[str, str]:
        return {case["name"]: case["session_id"] for case in run["cases"] if case.get("session_id")}

    before, after = sessions(baseline), sessions(candidate)
    if set(before.values()).intersection(after.values()):
        raise ValueError("Use fresh session IDs for each comparison run")

    # A live candidate may have completed only a subset of the baseline's turns.
    common = [name for name in before if name in after]

    def groups(ids: dict[str, str]) -> dict[str, str]:
        first: dict[str, str] = {}
        return {name: first.setdefault(ids[name], name) for name in common}

    if groups(before) != groups(after):
        raise ValueError("Both runs must group the same turns into conversations")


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
    if "posted_fingerprint" in current or "posted_fingerprint" in base:
        if current.get("posted_fingerprint") != base.get("posted_fingerprint"):
            raise ValueError("Select matching posted cases for both targets")
        _check_comparison_sessions(baseline, candidate)
    if candidate_id == baseline_id:
        raise ValueError("select two distinct suite runs")
    if baseline["summary"]["status"] not in ("PASS", "FAIL"):
        raise ValueError("baseline must be completed")
    for data in (baseline, candidate):
        names = [r["name"] for r in data.get("cases", [])]
        if len(set(names)) != len(names):
            raise ValueError("comparison requires unique case names")
    before, after = ({r["name"]: r for r in data.get("cases", [])} for data in (baseline, candidate))
    # A case left out of either run's selection is not part of the comparison.
    filtered = {*base.get("filtered", []), *current.get("filtered", [])}
    summary = candidate["summary"]
    rows = []
    comparable = passed_before = passed_after = passed_both = 0
    pairs: dict[str, list[tuple[float, float]]] = {}
    for name in dict.fromkeys([*current.get("cases", []), *after, *base.get("cases", []), *before]):
        if name in filtered:
            continue
        a, b = before.get(name), after.get(name)
        left = (
            _evidence(a or {}, baseline["summary"]["status"])
            if a is not None or name in base.get("cases", [])
            else None
        )
        right = _evidence(b or {}, summary["status"]) if b is not None or name in current.get("cases", []) else None
        outcome = _outcome(left, right)
        # Exclude unreliable pairs without changing the recorded verdict or completion count.
        if outcome in ("improved", "regressed", "unchanged") and left and right:
            if left.exclusion_reason or right.exclusion_reason:
                outcome = "skipped"
            elif None not in (left.question, right.question) and left.question != right.question:
                outcome = "changed"
            elif (a or {}).get("definition") != (b or {}).get("definition"):
                outcome = "changed"
        pair = CaseComparison(name=name, baseline=left, candidate=right, outcome=outcome, scorers=[])
        matched = outcome in ("improved", "regressed", "unchanged")
        if matched and left and right:
            comparable += 1
            passed_before += int(left.status == "PASS")
            passed_after += int(right.status == "PASS")
            passed = left.status == right.status == "PASS"
            passed_both += int(passed)
            if left.pass_rate is not None and right.pass_rate is not None and a and b:
                xvals, yvals = a["averages"].copy(), b["averages"].copy()
                xvals["pass_rate"], yvals["pass_rate"] = left.pass_rate, right.pass_rate
            else:
                xvals, yvals = _paired_values(left, passed), _paired_values(right, passed)
            for key in sorted(xvals.keys() & yvals.keys()):
                if key.endswith("_ms") and not passed:
                    continue
                pairs.setdefault(key, []).append((xvals[key], yvals[key]))
                pair.deltas[key] = yvals[key] - xvals[key]
        first, second = _checks(a or {}), _checks(b or {})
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
        baseline_target=base.get("target"),
        candidate_target=current.get("target"),
        summary=ComparisonSummary(
            status=summary["status"],
            total=summary["total"],
            completed=sum(not r.get("skipped") for r in after.values()),
            baseline_total=baseline["summary"]["total"],
            comparable=comparable,
            baseline_passed=passed_before,
            candidate_passed=passed_after,
            pass_rate_delta=(
                mean(y - x for x, y in pairs["pass_rate"])
                if "pass_rate" in pairs
                else (passed_after - passed_before) / comparable
                if comparable
                else None
            ),
            counts=dict(Counter(row.outcome for row in rows)),
            passed_both=passed_both,
            paired=_paired_summary(pairs),
            sampled=bool(candidate.get("sampled") or baseline.get("sampled")),
        ),
        cases=rows,
    )


def _search_snapshot(data: dict[str, Any]) -> dict[str, Any]:
    """Align standalone searches by case name, or by query when a case has no name."""
    cases: list[dict[str, Any]] = []
    for row in data["results"]:
        name = row.get("name") or row["query"]
        if any(case["name"] == name for case in cases):
            raise ValueError(f"ambiguous search case identity: {name}")
        rank = row["first_rank"]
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
        "id": data.get("run_id"),
        "manifest": {
            "suite_id": data["id"],
            "metrics": [{k: m.get(k) for k in ("name", "parameters")} for m in data.get("measurements", [])],
            "cases": [case["name"] for case in cases],
            "filtered": data["configuration"].get("filtered", []),
        },
        "summary": {"total": len(cases), "status": data["status"]},
        "sampled": data["sampled"],
        "cases": cases,
    }


def _repeated_snapshot(data: dict[str, Any]) -> dict[str, Any]:
    """Align case rates, never pair arbitrary rounds or treat errors as quality changes."""
    summary = data["aggregate"]
    search = data["configuration"]["type"] == "SearchEval"
    recorded: dict[str, list[CaseEvidence]] = {}
    incomplete_history: set[str] = set()
    matching_rules = set()
    for run in data["runs"]:
        snapshot = _search_snapshot(run) if search else run
        if search and not run.get("error"):
            config = run["configuration"]
            matching_rules.add((config["match_on"], config["deduplicate"]))
            revision = run.get("corpus_revision") or run.get("metadata", {}).get("corpus_revision")
            if revision is not None and revision != data["configuration"].get("corpus_revision"):
                raise ValueError("inconsistent corpus revision in repeated report")
        if snapshot["manifest"]["suite_id"] != summary["suite_id"]:
            raise ValueError("inconsistent suite identity in repeated report")
        broken_sessions: set[str] = set()
        for row in snapshot["cases"]:
            observation = _evidence(row, snapshot["summary"]["status"])
            recorded.setdefault(row["name"], []).append(observation)
            # Only earlier execution errors invalidate a follow-up. A failed check still leaves real history.
            if observation.session_id:
                if observation.session_id in broken_sessions:
                    incomplete_history.add(row["name"])
                if observation.status in ("ERROR", "SKIPPED"):
                    broken_sessions.add(observation.session_id)
    rows = []
    for case in summary["cases"]:
        outcomes = case["outcomes"]
        evidence = recorded.get(case["name"], [])
        if any(e.question is not None and e.question != case["question"] for e in evidence):
            raise ValueError("inconsistent recorded question in repeated report")
        if (
            not outcomes
            or len(outcomes) != data["configuration"]["repeat"]
            or case["pass_rate"] != outcomes.count("PASS") / len(outcomes)
        ):
            raise ValueError("inconsistent pass rate in repeated report")
        if all(o in ("PASS", "FAIL") for o in outcomes) and [e.status for e in evidence] != outcomes:
            raise ValueError("incomplete repeated report")
        # Compare observations only with full coverage. A cheap partial run must not appear to save money.
        values = [_paired_values(e, True) for e in evidence]
        common = set.intersection(*(set(v) for v in values)) if values else set()
        definition = case["definition"]
        exclusion = None
        if search:
            # The saved configuration includes the effective default, even when match_on was omitted.
            definition = {**definition, "matching_rules": sorted(matching_rules)}
            if any(rule == "callable" for rule, _ in matching_rules):
                exclusion = "Cannot verify callable match_on"
            elif len(matching_rules) != 1:
                exclusion = "No consistent search matching rule"
        elif case["name"] in incomplete_history:
            exclusion = "Incomplete history from an earlier turn"
        elif definition["checks"] is None:
            exclusion = definition.get("unverified", "Cannot verify case inputs or scorers")
        rows.append(
            {
                "name": case["name"],
                "question": case["question"],
                "definition": definition,
                "exclusion_reason": exclusion,
                "averages": {key: (median if key.endswith("_ms") else mean)(v[key] for v in values) for key in common},
                "passed": case["pass_rate"] == 1,
                "pass_rate": case["pass_rate"],
                "error": "execution error" if "ERROR" in outcomes else None,
                "skipped": "SKIPPED" in outcomes,
                "score_reason": next((r["reason"] for r in case["reasons"]), None),
            }
        )
    filtered = data["configuration"]["filtered"]
    return {
        "id": data["id"],
        "manifest": {"suite_id": summary["suite_id"], "cases": [r["name"] for r in rows], "filtered": filtered},
        "summary": {"status": summary["status"], "total": len(rows)},
        "sampled": summary["sampled"],
        "cases": rows,
    }


def compare_saved(
    candidate: dict[str, Any], baseline: dict[str, Any], *, suite_id: Optional[str] = None
) -> SuiteComparison:
    """Compare saved JSON including grouped CLI reports. Never resolve a live suite."""

    def select(data: dict[str, Any]) -> dict[str, Any]:
        if "evaluations" in data:
            reports = data["evaluations"]
            if suite_id is None and len(reports) != 1:
                raise ValueError("select one evaluation with --suite")
            data = reports[suite_id] if suite_id else next(iter(reports.values()))
        return data

    def is_search(data: dict[str, Any]) -> bool:
        return data.get("configuration", {}).get("type") == "SearchEval"

    def snapshot(data: dict[str, Any], baseline: bool) -> dict[str, Any]:
        if "runs" in data:
            repeated = _repeated_snapshot(data)
            if baseline and repeated["summary"]["status"] == "ERROR":
                repeated["summary"]["status"] = "FAIL"
            return repeated
        if is_search(data):
            searches = _search_snapshot(data)
            # A search baseline whose searches partly failed is completed: its failed cases compare as errors.
            if baseline and searches["cases"] and searches["summary"]["status"] == "ERROR":
                searches["summary"]["status"] = "FAIL"
            return searches
        return data

    current, previous = select(candidate), select(baseline)
    if is_search(current) != is_search(previous):
        raise ValueError("comparison requires reports of the same evaluation type")
    if ("runs" in current) != ("runs" in previous):
        raise ValueError("select two repeated reports or two single runs")
    if "runs" in current:
        left, right = previous["configuration"], current["configuration"]
        pages = left.get("page_revisions", {})
        other = right.get("page_revisions", {})
        if (
            current["aggregate"]["corpus_changed"]
            or previous["aggregate"]["corpus_changed"]
            or left.get("corpus_revision") != right.get("corpus_revision")
            or (left.get("corpus_revisions") or [None])[0] != (right.get("corpus_revisions") or [None])[0]
            or left.get("search_corpus_revision") != right.get("search_corpus_revision")
            or any(pages[k] != other[k] for k in pages.keys() & other.keys())
        ):
            raise ValueError("cannot compare different corpus revisions")
    current, previous = snapshot(current, baseline=False), snapshot(previous, baseline=True)
    return compare_runs(
        current.get("id") or "candidate",
        current,
        previous.get("id") or "baseline",
        previous,
        suite_id=suite_id,
    )
