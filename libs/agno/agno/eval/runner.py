"""Ordered local execution of heterogeneous evaluations."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Callable, Optional, Sequence, Union

from agno.eval._report import Metadata, resolve_metadata, safe_data
from agno.eval.comparison import suite_manifest
from agno.eval.search import SearchEval, SearchEvalResult
from agno.eval.suite import CaseResult, EvalSuite, SuiteResult, _arun_selected

Evaluation = Union[EvalSuite, SearchEval]


@dataclass
class EvaluationResults:
    results: dict[str, Union[SearchEvalResult, SuiteResult]]
    timestamp: str
    duration_seconds: float
    metadata: dict[str, Any]
    configuration: dict[str, Any]

    @property
    def status(self) -> str:
        if any(
            isinstance(s, SuiteResult) and any(c.error or c.skipped or c.timed_out for c in s.results)
            for s in self.results.values()
        ):
            return "ERROR"
        if any(result.status == "ERROR" for result in self.results.values()):
            return "ERROR"
        if any(result.status == "FAIL" for result in self.results.values()):
            return "FAIL"
        return "PASS"

    @property
    def exit_code(self) -> int:
        return {"PASS": 0, "FAIL": 1, "ERROR": 2}[self.status]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "timestamp": self.timestamp,
            "duration_seconds": self.duration_seconds,
            "metadata": self.metadata,
            "configuration": self.configuration,
            "evaluations": {key: report.to_dict() for key, report in self.results.items()},
        }


def _select(
    evaluations: Sequence[Evaluation],
    suite: Optional[str],
    name: Optional[str],
    tag: Optional[str],
    limit: Optional[int],
    workers: Optional[int],
    *,
    listing: bool = False,
) -> list[Evaluation]:
    if not evaluations or not all(isinstance(e, (EvalSuite, SearchEval)) for e in evaluations):
        raise ValueError("expected evaluations, not mixed cases and evaluations")
    if len({e.id for e in evaluations}) != len(evaluations) or any(not e.id for e in evaluations):
        raise ValueError("evaluation ids must be unique and nonempty")
    selected = [e for e in evaluations if suite is None or e.id == suite]
    if not selected:
        raise ValueError(f"unknown evaluation {suite}")
    if limit is not None or workers is not None:
        if len(selected) != 1 or not isinstance(selected[0], SearchEval):
            raise ValueError("limit and workers require selecting one search evaluation")
        if any(n is not None and (type(n) is not int or n < 1) for n in (limit, workers)):
            raise ValueError("limit and workers must be positive")
    matched = [ev for ev in selected if ev.select(tag=tag, name=name)]
    if not matched:
        raise ValueError("no cases matched the selected name and tag")
    for ev in matched:
        if isinstance(ev, EvalSuite):
            for case in ev._resolve(name=name, tag=tag):
                case._validate_ready()
        elif not listing and all(case.expect_empty for case in ev.select(tag=tag, name=name, limit=limit)):
            raise ValueError("no retrievable cases selected")
    return matched


def _search_error(ev: SearchEval, timestamp: str, error: str, *, sampled: bool) -> SearchEvalResult:
    """The report of a search evaluation that has no results"""
    return SearchEvalResult(
        ev.id, ev.name, timestamp, [], [], {}, 0.0, sampled, None, {}, {"type": "SearchEval"}, error=error
    )


async def arun_evals(
    evaluations: Sequence[Evaluation],
    *,
    suite: Optional[str] = None,
    name: Optional[str] = None,
    tag: Optional[str] = None,
    limit: Optional[int] = None,
    workers: Optional[int] = None,
    db: Any = None,
    judge_model: Any = None,
    default_timeout: int = 120,
    metadata: Optional[Metadata] = None,
    on_case_end: Optional[Callable[[Any, Any], None]] = None,
) -> EvaluationResults:
    selected = _select(evaluations, suite, name, tag, limit, workers)
    start = perf_counter()
    timestamp = datetime.now(timezone.utc).isoformat()
    extra = await resolve_metadata(metadata)
    reports: dict[str, Union[SearchEvalResult, SuiteResult]] = {}
    config: dict[str, Any] = {}
    catalogs: dict[int, Any] = {}
    cancelled = False
    for ev in selected:
        config[ev.id] = {"name": ev.name, "type": type(ev).__name__, "tag": tag, "case": name}
        if isinstance(ev, SearchEval):
            sampled = tag is not None or name is not None or limit is not None
            if cancelled:
                error = "skipped: suite aborted after cancelled run"
                search_report = _search_error(ev, timestamp, error, sampled=sampled)
            else:
                try:
                    search_report = await ev._arun(
                        tag=tag, name=name, limit=limit, workers=workers, on_case_end=on_case_end, catalogs=catalogs
                    )
                except Exception as exc:
                    # Kept in the report, so the evaluations that already finished are not lost.
                    error = safe_data(f"{type(exc).__name__}: {exc}")
                    search_report = _search_error(ev, timestamp, error, sampled=sampled)
            reports[ev.id] = search_report
            config[ev.id]["corpus_revision"] = search_report.corpus_revision
        else:
            cases = ev._resolve(name=name, tag=tag)
            sampled = name is not None or tag is not None
            if cancelled:
                reports[ev.id] = SuiteResult(
                    results=[CaseResult._skipped(case, "CANCELLED") for case in cases],
                    manifest=suite_manifest(ev, cases),
                    sampled=sampled,
                    _metrics=ev.metrics,
                )
                continue
            report = await _arun_selected(
                cases,
                suite=ev,
                sampled=sampled,
                db=db,
                judge_model=judge_model,
                default_timeout=default_timeout,
                on_case_end=on_case_end,
            )
            reports[ev.id] = report
            cancelled = report.status == "CANCELLED"
    return EvaluationResults(reports, timestamp, perf_counter() - start, extra, config)


def run_evals(evaluations: Sequence[Evaluation], **kwargs: Any) -> EvaluationResults:
    return asyncio.run(arun_evals(evaluations, **kwargs))
