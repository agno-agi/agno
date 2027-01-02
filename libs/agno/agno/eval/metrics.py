"""Small, composable measurements. Thresholds apply to the whole dataset."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, is_dataclass
from statistics import median
from typing import TYPE_CHECKING, Any, Literal, Optional, Sequence

if TYPE_CHECKING:
    from agno.eval.search import SearchCaseResult


def _check(value: float, name: str, upper: float = math.inf) -> None:
    if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= upper:
        raise ValueError(f"invalid {name}: {value!r}")


@dataclass(frozen=True)
class MetricResult:
    name: str
    parameters: dict[str, Any]
    value: Optional[float]
    threshold: Optional[float]
    direction: Literal["min", "max"]
    passed: Optional[bool]
    unit: str
    count: int
    total: int


class Metric:
    """Implement score(row) for a mean, or override aggregate for a different reduction."""

    unit = "ratio"
    direction: Literal["min", "max"] = "min"
    threshold: Optional[float] = None
    include_empty = False

    def score(self, row: SearchCaseResult) -> Optional[float]:
        raise NotImplementedError

    def aggregate(self, values: Sequence[float]) -> Optional[float]:
        return sum(values) / len(values) if values else None

    def measure(self, rows: Sequence[SearchCaseResult], index: int, *, gate: bool = True) -> MetricResult:
        values = [row.scores[index] for row in rows if self.include_empty or not row.expect_empty]
        return self._summarize(values, gate=gate)

    def _summarize(self, values: Sequence[Optional[float]], *, gate: bool, require_all: bool = False) -> MetricResult:
        observed = [v for v in values if v is not None]
        value = self.aggregate(observed) if observed else None
        passed = None
        if gate and self.threshold is not None:
            passed = (
                value is not None
                and (not require_all or len(observed) == len(values))
                and (
                    (value >= self.threshold if self.direction == "min" else value <= self.threshold)
                    # Summed USD charges can exceed an inclusive limit by a rounding error.
                    or (self.unit == "USD" and math.isclose(value, self.threshold, rel_tol=1e-12))
                )
            )
        params: dict[str, Any] = asdict(self) if is_dataclass(self) else {}
        return MetricResult(
            type(self).__name__,
            params,
            value,
            self.threshold,
            self.direction,
            passed,
            self.unit,
            len(observed),
            len(values),
        )


@dataclass(frozen=True)
class RankingMetric(Metric):
    k: int
    min_score: Optional[float] = None

    def __post_init__(self) -> None:
        if type(self.k) is not int or self.k < 1:
            raise ValueError("k must be a positive integer")
        if self.min_score is not None:
            _check(self.min_score, "min_score", 1)

    @property
    def threshold(self) -> Optional[float]:
        return self.min_score


class HitRate(RankingMetric):
    def score(self, row: SearchCaseResult) -> float:
        return float(row.first_rank is not None and row.first_rank <= self.k)


class Recall(RankingMetric):
    def score(self, row: SearchCaseResult) -> float:
        relevant = set(row.expected)
        return len(relevant.intersection(row.ranked[: self.k])) / len(relevant)


class Precision(RankingMetric):
    """Unfilled positions count as misses."""

    def score(self, row: SearchCaseResult) -> float:
        return sum(item in row.expected for item in row.ranked[: self.k]) / self.k


class MRR(RankingMetric):
    def score(self, row: SearchCaseResult) -> float:
        return 1 / row.first_rank if row.first_rank and row.first_rank <= self.k else 0.0


@dataclass(frozen=True)
class Latency(Metric):
    """Median at p50, otherwise nearest rank among successful searches, excluding queue time."""

    percentile: float = 95
    max_ms: Optional[float] = None
    unit = "ms"
    direction: Literal["min", "max"] = "max"

    def __post_init__(self) -> None:
        _check(self.percentile, "percentile", 100)
        if not self.percentile:
            raise ValueError("percentile must be positive")
        if self.max_ms is not None:
            _check(self.max_ms, "max_ms")

    @property
    def threshold(self) -> Optional[float]:
        return self.max_ms

    def score(self, row: SearchCaseResult) -> Optional[float]:
        return None if row.error else row.latency_ms

    def aggregate(self, values: Sequence[float]) -> Optional[float]:
        if values and self.percentile == 50:
            return median(values)
        return sorted(values)[math.ceil(self.percentile * len(values) / 100) - 1] if values else None


@dataclass(frozen=True)
class ErrorRate(Metric):
    max_rate: Optional[float] = None
    direction: Literal["min", "max"] = "max"
    include_empty = True

    def __post_init__(self) -> None:
        if self.max_rate is not None:
            _check(self.max_rate, "max_rate", 1)

    @property
    def threshold(self) -> Optional[float]:
        return self.max_rate

    def score(self, row: SearchCaseResult) -> float:
        return float(row.error is not None)


class FirstText(Latency):
    """Milliseconds from target invocation to the first visible answer text."""


class CompletionTime(Latency):
    """Milliseconds through completion, including follow-ups and excluding grading."""


class ToolCalls(Metric):
    """Mean tool executions per run."""

    unit = "calls"
    direction: Literal["min", "max"] = "max"


@dataclass(frozen=True)
class Cost(Metric):
    """Mean model cost of serving the user, including follow-ups, excluding judges."""

    max_cost: Optional[float] = None

    def __post_init__(self) -> None:
        if self.max_cost is not None:
            _check(self.max_cost, "max_cost")

    @property
    def threshold(self) -> Optional[float]:
        return self.max_cost

    unit = "USD"
    direction: Literal["min", "max"] = "max"


@dataclass(frozen=True)
class TermCoverage(Metric):
    """Fraction of labeled questions with all expected terms in initial context."""

    min_score: Optional[float] = None

    def __post_init__(self) -> None:
        if self.min_score is not None:
            _check(self.min_score, "min_score", 1)

    @property
    def threshold(self) -> Optional[float]:
        return self.min_score
