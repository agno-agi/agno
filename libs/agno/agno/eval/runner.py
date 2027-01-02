"""Ordered local execution of heterogeneous evaluations."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Callable, Optional, Sequence, Union

from agno.eval._report import Metadata, resolve_metadata, safe_data
from agno.eval.comparison import suite_manifest
from agno.eval.repeat import RepeatedResult, _aggregate, _case_records, _conversation
from agno.eval.search import SearchEval, SearchEvalResult, _positive
from agno.eval.suite import (
    Case,
    CaseResult,
    EvalSuite,
    SuiteResult,
    _arun_selected,
    _call_hook,
    _copy_dependencies,
    _new_session_id,
    _session_setup,
)

Evaluation = Union[EvalSuite, SearchEval]


@dataclass
class EvaluationResults:
    results: dict[str, Union[SearchEvalResult, SuiteResult, RepeatedResult]]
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


def _fresh_cases(selected: Sequence[Case]) -> tuple[Case, ...]:
    """Share turns only within the same target, user and conversation in this round."""
    sessions: dict[tuple[int, Optional[str], str], str] = {}
    cases = []
    for case in selected:
        session_id = _new_session_id(case)
        if case.session_id:
            session_id = sessions.setdefault(_conversation(case), session_id)
        cases.append(
            replace(
                case,
                session_id=session_id,
                setup=_session_setup(case.setup, session_id, repeated=True) if case.setup is not None else None,
                input=deepcopy(case.input),
                metadata=_copy_dependencies(case.metadata) if case.metadata is not None else None,
                knowledge_filters=deepcopy(case.knowledge_filters),
            )
        )
    return tuple(cases)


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
    repeat: int = 1,
    setup: Optional[Callable[[], Any]] = None,
    on_case_start: Optional[Callable[[Any], None]] = None,
    on_run_event: Optional[Callable[[Any, Any], None]] = None,
) -> EvaluationResults:
    """Run the same selection in order each round, stopping all remaining work on cancellation."""
    _positive(repeat, "repeat")
    selected = _select(evaluations, suite, name, tag, limit, workers)
    start = perf_counter()
    timestamp = datetime.now(timezone.utc).isoformat()
    extra: Optional[dict[str, Any]] = None
    reports: dict[str, Union[SearchEvalResult, SuiteResult, RepeatedResult]] = {}
    config: dict[str, Any] = {}
    history: dict[str, list[Union[SearchEvalResult, SuiteResult]]] = {ev.id: [] for ev in selected}
    cases = {e.id: e._resolve(name=name, tag=tag) for e in selected if isinstance(e, EvalSuite)}
    queries = {e.id: e.select(name=name, tag=tag, limit=limit) for e in selected if isinstance(e, SearchEval)}
    # A timed-out sync search can still occupy a worker in the next round.
    capacity = {e.id: asyncio.Semaphore(workers or e.workers) for e in selected if isinstance(e, SearchEval)}
    records: dict[str, dict[str, Any]] = {}
    for ev in selected:
        config[ev.id] = {"name": ev.name, "type": type(ev).__name__, "tag": tag, "case": name}
        if repeat > 1:
            selection = queries[ev.id] if isinstance(ev, SearchEval) else cases[ev.id]
            records[ev.id] = _case_records(selection, judge_model=judge_model)
            config[ev.id].update(
                repeat=repeat,
                corpus_revisions=[],
                type="SearchEval" if isinstance(ev, SearchEval) else "EvalSuite",
            )
            if isinstance(ev, SearchEval):
                config[ev.id].update(limit=limit, workers=workers or ev.workers)
            else:
                config[ev.id]["default_timeout"] = default_timeout

    cancelled = False
    for _ in range(repeat):
        catalogs: dict[int, Any] = {}
        setup_error = None
        if setup is not None:
            try:
                await _call_hook(setup)
            except Exception as exc:
                setup_error = safe_data(f"setup: {type(exc).__name__}: {exc}")
        if not setup_error:
            try:
                # Setup may publish a new snapshot. Resolve live metadata after it, once per round.
                current = await resolve_metadata(metadata)
                if extra is None:
                    extra = current
                if repeat > 1:
                    for ev in selected:
                        config[ev.id]["corpus_revisions"].append(current.get("corpus_revision"))
            except Exception as exc:
                if repeat == 1:
                    raise
                setup_error = safe_data(f"metadata: {type(exc).__name__}: {exc}")
        for ev in selected:
            if isinstance(ev, SearchEval):
                sampled = len(queries[ev.id]) < len(ev.cases)
                try:
                    if cancelled or setup_error:
                        search_report = _search_error(
                            ev, timestamp, setup_error or "skipped: suite aborted after cancelled run", sampled=sampled
                        )
                    else:
                        search_report = await ev._arun(
                            tag=tag,
                            name=name,
                            limit=limit,
                            workers=workers,
                            on_case_end=on_case_end,
                            catalogs=catalogs,
                            selected=queries[ev.id],
                            capacity=capacity[ev.id],
                        )
                except Exception as exc:
                    error = safe_data(f"{type(exc).__name__}: {exc}")
                    search_report = _search_error(ev, timestamp, error, sampled=sampled)
                history[ev.id].append(search_report)
                if repeat == 1:
                    config[ev.id]["corpus_revision"] = search_report.corpus_revision
            else:
                chosen = cases[ev.id]
                sampled = len(chosen) < len(ev.cases)
                if cancelled or setup_error:
                    skipped = [CaseResult._skipped(c, "CANCELLED") for c in chosen]
                    if setup_error:
                        for row in skipped:
                            row.error = setup_error
                    report = SuiteResult(
                        results=skipped, manifest=suite_manifest(ev, chosen), sampled=sampled, _metrics=ev.metrics
                    )
                else:
                    report = await _arun_selected(
                        _fresh_cases(chosen) if repeat > 1 else chosen,
                        suite=ev,
                        sampled=sampled,
                        db=db,
                        judge_model=judge_model,
                        default_timeout=default_timeout,
                        on_case_start=on_case_start,
                        on_case_end=on_case_end,
                        on_run_event=on_run_event,
                    )
                    cancelled = report.status == "CANCELLED"
                history[ev.id].append(report)
        if cancelled:
            break

    for ev in selected:
        runs = history[ev.id]
        if repeat == 1:
            reports[ev.id] = runs[0]
        else:
            rows = queries[ev.id] if isinstance(ev, SearchEval) else cases[ev.id]
            reports[ev.id] = _aggregate(ev, rows, runs, config[ev.id], records[ev.id])
    return EvaluationResults(reports, timestamp, perf_counter() - start, extra or {}, config)


def run_evals(evaluations: Sequence[Evaluation], *, repeat: int = 1, **kwargs: Any) -> EvaluationResults:
    return asyncio.run(arun_evals(evaluations, repeat=repeat, **kwargs))
