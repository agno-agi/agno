"""Ordered local execution of heterogeneous evaluations."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Callable, Optional, Sequence, Union

from agno.eval._corpus import _catalogs
from agno.eval._report import Metadata, knowledge_info, resolve_metadata, resource_id
from agno.eval.agent_as_judge import _DEFAULT_JUDGE_MODEL_ID
from agno.eval.comparison import suite_manifest
from agno.eval.search import SearchEval, SearchEvalResult
from agno.eval.suite import Case, CaseResult, EvalSuite, SuiteResult, arun_cases
from agno.scorer.judge import JudgeScorer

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
        if any(result.status == "DIAGNOSTIC" for result in self.results.values()):
            return "DIAGNOSTIC"
        if any(result.status == "FAIL" for result in self.results.values()):
            return "FAIL"
        if any(result.status == "SAMPLE" for result in self.results.values()):
            return "SAMPLE"
        return "PASS"

    @property
    def exit_code(self) -> int:
        return {"PASS": 0, "DIAGNOSTIC": 0, "SAMPLE": 0, "FAIL": 1, "ERROR": 2}[self.status]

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
    gate: bool = True,
    category: Optional[str] = None,
) -> list[Evaluation]:
    if not evaluations or not all(isinstance(e, (EvalSuite, SearchEval)) for e in evaluations):
        raise ValueError("expected evaluations, not mixed cases and evaluations")
    if len({e.id for e in evaluations}) != len(evaluations) or any(not e.id for e in evaluations):
        raise ValueError("evaluation ids must be unique and nonempty")
    selected = [e for e in evaluations if suite is None or e.id == suite]
    if not selected:
        raise ValueError(f"unknown evaluation {suite}")
    if type(gate) is not bool:
        raise ValueError("gate must be a boolean")
    if not gate or limit is not None or workers is not None:
        if len(selected) != 1 or not isinstance(selected[0], SearchEval):
            raise ValueError("limit, workers and no-gate require selecting one search evaluation")
        if any(n is not None and (type(n) is not int or n < 1) for n in (limit, workers)):
            raise ValueError("limit and workers must be positive")
    for ev in selected:
        if isinstance(ev, SearchEval):
            if not ev.select(tag=tag, name=name, category=category):
                raise ValueError(f"no cases matched in search evaluation {ev.id!r}, check name, tag and category")
        elif category is not None:
            raise ValueError("category requires a search evaluation, select one with --suite")
        elif not ev.select(tag=tag, name=name):
            raise ValueError("no cases matched in at least one evaluation, select a suite or change the filter")
    return selected


def _judge_id(case: Case, row: CaseResult, default: Any) -> Optional[str]:
    # A scorer owning the criteria supersedes both the suite and runner defaults.
    for check in case.scorers:
        if isinstance(check, JudgeScorer) and (check.use_case_criteria or not case.criteria):
            return resource_id(check.model)
    configured = case.judge_model or default
    if configured is None and row.judge_passed is not None:
        return _DEFAULT_JUDGE_MODEL_ID
    return resource_id(configured)


async def arun_evals(
    evaluations: Sequence[Evaluation],
    *,
    suite: Optional[str] = None,
    name: Optional[str] = None,
    tag: Optional[str] = None,
    category: Optional[str] = None,
    limit: Optional[int] = None,
    workers: Optional[int] = None,
    gate: bool = True,
    db: Any = None,
    judge_model: Any = None,
    default_timeout: int = 120,
    metadata: Optional[Metadata] = None,
    on_case_end: Optional[Callable[[Any, Any], None]] = None,
) -> EvaluationResults:
    selected = _select(evaluations, suite, name, tag, limit, workers, gate, category=category)
    start = perf_counter()
    timestamp = datetime.now(timezone.utc).isoformat()
    extra = await resolve_metadata(metadata)
    reports: dict[str, Union[SearchEvalResult, SuiteResult]] = {}
    config: dict[str, Any] = {}
    catalogs: dict[int, Any] = {}
    for ev in selected:
        config[ev.id] = {"name": ev.name, "type": type(ev).__name__, "tag": tag, "case": name}
        if isinstance(ev, SearchEval):
            if category is not None:
                config[ev.id]["category"] = category
            token = _catalogs.set(catalogs)
            try:
                search_report = await ev.arun(
                    name=name,
                    tag=tag,
                    category=category,
                    limit=limit,
                    workers=workers,
                    on_case_end=on_case_end,
                    **({"gate": False} if not gate else {}),
                )
            finally:
                _catalogs.reset(token)
            reports[ev.id] = search_report
            config[ev.id]["corpus_revision"] = search_report.corpus_revision
        else:
            cases = ev._resolve(name=name, tag=tag)
            manifest = suite_manifest(ev, cases, judge_model)
            report = await arun_cases(
                cases, db=db, judge_model=judge_model, default_timeout=default_timeout, on_case_end=on_case_end
            )
            report.manifest = manifest
            reports[ev.id] = report
            config[ev.id]["cases"] = [
                {
                    "name": case.name,
                    "model": resource_id(getattr(row.response, "model", None)),
                    "judge_model": _judge_id(case, row, judge_model),
                    **knowledge_info(getattr(case.agent or case.team, "knowledge", None)),
                    "timeout_seconds": case.timeout_seconds or default_timeout,
                }
                for case, row in zip(cases, report.results)
            ]
            if any(row.skipped or getattr(row.response, "is_cancelled", False) for row in report.results):
                break
    return EvaluationResults(reports, timestamp, perf_counter() - start, extra, config)


def run_evals(evaluations: Sequence[Evaluation], **kwargs: Any) -> EvaluationResults:
    return asyncio.run(arun_evals(evaluations, **kwargs))
