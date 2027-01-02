"""Observe one streamed turn. Keep only bounded facts after grading."""

from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import TYPE_CHECKING, Any, Optional, Sequence

from agno.eval.metrics import (
    CompletionTime,
    Cost,
    FirstText,
    Metric,
    MetricResult,
    RankingMetric,
    TermCoverage,
    ToolCalls,
)
from agno.eval.search import Identifier, SearchCaseResult, _first_rank, _identifier
from agno.knowledge.page.context import _PageObservation
from agno.metrics import BaseMetrics, RunMetrics

if TYPE_CHECKING:
    from agno.eval.suite import CaseResult


@dataclass(frozen=True)
class RetrievalExpectation:
    """Alternate acceptable sources and literal terms expected in the initial context."""

    sources: Sequence[Identifier] = ()
    expected_terms: Sequence[str] = ()

    def __post_init__(self) -> None:
        if isinstance(self.sources, str) or isinstance(self.expected_terms, str):
            raise TypeError("sources and expected_terms must be sequences")
        if not self.sources and not self.expected_terms:
            raise ValueError("provide sources or expected_terms")
        if any(not isinstance(t, str) or not t.strip() for t in self.expected_terms):
            raise ValueError("expected_terms must contain nonblank strings")
        object.__setattr__(self, "sources", tuple(dict.fromkeys(_identifier(s) for s in self.sources)))
        object.__setattr__(self, "expected_terms", tuple(dict.fromkeys(self.expected_terms)))


def _retrieval(
    observed: Optional[_PageObservation], labels: Optional[RetrievalExpectation], tools: Any
) -> dict[str, Any]:
    evidence = observed.evidence if observed else None
    sources = list(labels.sources) if labels else []
    terms = list(labels.expected_terms) if labels else []
    row: dict[str, Any] = {
        "sources": sources,
        "expected_terms": terms,
        "state": "unobserved",
        "first_rank": None,
        "missing_terms": None,
    }
    if evidence is None or observed is None:
        return row
    pages = evidence.pages
    ranked = list(dict.fromkeys(p.path for p in pages))
    search: Any = evidence.search or {}
    row.update(
        state="error" if evidence.error else "observed",
        error="search_unavailable" if evidence.error else None,
        ranked=ranked,
        first_rank=_first_rank(ranked, sources),
        partial=bool(search.get("partial")),
        truncated=bool(search.get("truncated")),
        omitted_count=search.get("omitted_count", 0),
        pages=[dict(path=p.path, revision=p.revision, coverage=p.coverage, unavailable=p.unavailable) for p in pages],
    )
    if not evidence.error and terms:
        # Only count text in the actual renderer output. Never join adjacent pages.
        rendered = (observed.rendered or "").casefold()
        missing = [
            term
            for term in terms
            if term.casefold() not in rendered or not any(term.casefold() in page.body.casefold() for page in pages)
        ]
        row["missing_terms"] = missing
        recovered: dict[str, str] = {}
        for tool in tools or ():
            if tool.tool_call_error or tool.confirmed is False or tool.is_paused or not isinstance(tool.result, str):
                continue
            for term in missing:
                if term.casefold() in tool.result.casefold():
                    recovered.setdefault(term, tool.tool_name)
        row["recovered_by"] = recovered
    return row


class _Stream:
    def __init__(self, team: bool):
        self.prefix = "Team" if team else ""
        self.run_id: Optional[str] = None
        self.data: dict[str, Any] = dict(
            model_requests=0,
            first_request_ms=None,
            first_text_ms=None,
            last_text_ms=None,
            completion_ms=None,
            complete=False,
        )
        self.start = perf_counter()

    def record(self, event: Any) -> None:
        if getattr(event, "parent_run_id", None):
            return
        name = getattr(event, "event", "")
        if name not in (
            self.prefix + "RunStarted",
            self.prefix + "RunContent",
            self.prefix + "RunCompleted",
            self.prefix + "ModelRequestStarted",
            self.prefix + "ModelRequestCompleted",
        ):
            return
        run_id = getattr(event, "run_id", None)
        if self.run_id and run_id and self.run_id != run_id:
            return
        self.run_id = self.run_id or run_id
        if name.endswith("ModelRequestCompleted"):
            ttft = getattr(event, "time_to_first_token", None)
            if self.data["model_requests"] == 1 and ttft is not None:
                self.data["provider_ttft_ms"] = ttft * 1000
            return
        elapsed = round((perf_counter() - self.start) * 1000, 3)
        if name.endswith("ModelRequestStarted"):
            if not self.data["model_requests"]:
                self.data["first_request_ms"] = elapsed
            self.data["model_requests"] += 1
        elif name.endswith("RunContent"):
            text = getattr(event, "content", None)
            if isinstance(text, str) and text.strip():
                if self.data["first_text_ms"] is None:
                    self.data["first_text_ms"] = elapsed
                self.data["last_text_ms"] = elapsed
        elif name.endswith("RunCompleted"):
            self.data["completion_ms"] = elapsed
            self.data["complete"] = True

    def finish(
        self, result: CaseResult, observed: Optional[_PageObservation], labels: Optional[RetrievalExpectation]
    ) -> None:
        result.timing = self.data
        metrics = result.metrics
        if observed:
            result.timing["retrieval_ms"] = observed.duration_ms
        if observed or labels:
            result.retrieval = _retrieval(observed, labels, getattr(result.response, "tools", None))
        result.usage = _usage(metrics)
        # An aggregate can contain just the priced requests in a multi-call turn.
        for message in getattr(result.response, "messages", None) or ():
            if message.role != "assistant" or message.from_history:
                continue
            if message.metrics and message.metrics.total_tokens and message.metrics.cost is None:
                result.usage.update(reader_cost=None, total_cost=None)
                break
        result.usage["tool_calls"] = len(result.tools_called) if result.response is not None else None


def _coverage(usage: dict[str, Any], role: str, metrics: BaseMetrics) -> None:
    # Use the same fallback as run aggregation for token-only observations
    # without explicit request counts. Empty metrics remain neutral.
    combined = RunMetrics.from_dict(usage.get("cost_coverage", {}).get(role, {}))
    combined._merge_cost(metrics)
    if combined.priced_calls or combined.unpriced_calls:
        usage.setdefault("cost_coverage", {})[role] = combined.to_dict()


def _usage(metrics: Optional[RunMetrics]) -> dict[str, Any]:
    # Reader includes follow-ups. The latter are a breakdown, never a second charge.
    usage: dict[str, Any] = {
        "reader_cost": metrics.cost if metrics and not metrics.unpriced_calls else None,
        "judge_cost": 0.0,
    }
    if metrics is not None:
        _coverage(usage, "reader", metrics)
        _coverage(usage, "total", metrics)
        followups = RunMetrics()
        for role, entries in (metrics.details or {}).items():
            if any(m.cost is None or m.unpriced_calls for m in entries):
                usage["reader_cost"] = None
            if role.endswith("followup_model"):
                for entry in entries:
                    followups._merge_cost(entry)
                usage["followup_cost"] = None if followups.unpriced_calls else followups.cost
        if "followup_cost" in usage:
            _coverage(usage, "followup", followups)
    usage["total_cost"] = usage["reader_cost"]
    return usage


def _judge_usage(usage: dict[str, Any], metrics: Optional[RunMetrics]) -> None:
    reader, judge, cost = (
        usage.get("reader_cost"),
        usage.get("judge_cost"),
        metrics.cost if metrics and not metrics.unpriced_calls else None,
    )
    judge = usage["judge_cost"] = judge + cost if judge is not None and cost is not None else None
    usage["total_cost"] = reader + judge if reader is not None and judge is not None else None
    for role in ("judge", "total"):
        _coverage(usage, role, metrics or RunMetrics(unpriced_calls=1))


def _measure(metric: Metric, rows: Sequence[CaseResult], *, gate: bool) -> MetricResult:
    values: list[Optional[float]] = []
    for row in rows:
        retrieval = row.retrieval
        if isinstance(metric, RankingMetric):
            if not retrieval.get("sources"):
                continue
            if retrieval.get("state") != "observed":
                values.append(None)
                continue
            ranked = SearchCaseResult(
                row.question or "",
                retrieval["sources"],
                row.name,
                row.tags,
                None,
                False,
                retrieval["ranked"],
                retrieval["first_rank"],
                0,
                None,
            )
            values.append(metric.score(ranked))
        elif isinstance(metric, TermCoverage):
            if not retrieval.get("expected_terms"):
                continue
            missing = retrieval.get("missing_terms")
            values.append(None if missing is None else float(not missing))
        elif isinstance(metric, (FirstText, CompletionTime)):
            key = "first_text_ms" if isinstance(metric, FirstText) else "completion_ms"
            values.append(row.timing.get(key) if row.timing.get("complete") else None)
        elif isinstance(metric, (Cost, ToolCalls)):
            values.append(row.usage.get("reader_cost" if isinstance(metric, Cost) else "tool_calls"))
        else:
            raise ValueError(f"unsupported suite metric: {type(metric).__name__}")
    return metric._summarize(values, gate=gate, require_all=True)
