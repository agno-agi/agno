from dataclasses import asdict, dataclass
from dataclasses import fields as dc_fields
from enum import Enum
from time import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple, Union

from agno.utils.timer import Timer


class ModelType(str, Enum):
    """Identifies the functional role of a model within an agent run."""

    MODEL = "model"
    OUTPUT_MODEL = "output_model"
    PARSER_MODEL = "parser_model"
    MEMORY_MODEL = "memory_model"
    REASONING_MODEL = "reasoning_model"
    SESSION_SUMMARY_MODEL = "session_summary_model"
    LEARNING_MODEL = "learning_model"
    COMPRESSION_MODEL = "compression_model"
    COMPACTION_MODEL = "compaction_model"
    FOLLOWUP_MODEL = "followup_model"


if TYPE_CHECKING:
    from agno.models.base import Model
    from agno.models.decision.base import DecisionModel
    from agno.models.message import Message
    from agno.models.response import ModelResponse


# ---------------------------------------------------------------------------
# Base Metrics
# ---------------------------------------------------------------------------


class _CostCoverage:
    # Concrete metrics append coverage fields after positional arguments to preserve their order.
    cost_source: Optional[str] = None
    priced_calls: int = 0
    unpriced_calls: int = 0


@dataclass
class BaseMetrics(_CostCoverage):
    """Token consumption metrics shared across all metric types."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    audio_input_tokens: int = 0
    audio_output_tokens: int = 0
    audio_total_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0
    # Sum of known USD amounts. Check unpriced_calls before using it as a complete total.
    cost: Optional[float] = None

    def _merge_cost(self, right: "BaseMetrics", *, base: Optional["BaseMetrics"] = None) -> None:
        """Combine coverage before mutating tokens. An empty accumulator is neutral."""

        def coverage(value: "BaseMetrics") -> Tuple[int, int]:
            if value.priced_calls or value.unpriced_calls:
                return value.priced_calls, value.unpriced_calls
            # Older records have no request counts. Treat each non-empty record as one observation.
            if value.cost is not None:
                return 1, 0
            return 0, int(
                bool(
                    value.total_tokens
                    or value.input_tokens
                    or value.output_tokens
                    or value.audio_total_tokens
                    or value.cache_read_tokens
                    or value.cache_write_tokens
                    or value.reasoning_tokens
                )
            )

        left = base if base is not None else self
        known_a, unknown_a = coverage(left)
        known_b, unknown_b = coverage(right)
        a, b = left.cost, right.cost
        sources = {src for src in (left.cost_source, right.cost_source) if src}
        self.cost_source = "mixed" if len(sources) > 1 else next(iter(sources), None)
        self.priced_calls = known_a + known_b
        self.unpriced_calls = unknown_a + unknown_b
        self.cost = (a or 0.0) + (b or 0.0) if a is not None or b is not None else None


# ---------------------------------------------------------------------------
# Model Metrics
# ---------------------------------------------------------------------------


@dataclass
class ModelMetrics(BaseMetrics):
    """Metrics for a specific model, aggregated by (provider, id).

    Run details keep child calls separate until the database knows which children
    have their own rows. Session details sum each model across runs.
    """

    id: str = ""
    provider: str = ""
    provider_metrics: Optional[Dict[str, Any]] = None
    cost_source: Optional[str] = None
    priced_calls: int = 0
    unpriced_calls: int = 0

    child_run_ids: Optional[List[str]] = None

    def accumulate(self, other: "ModelMetrics") -> None:
        """Add token counts and cost from another ModelMetrics into this one."""
        self._merge_cost(other)
        self.input_tokens += other.input_tokens or 0
        self.output_tokens += other.output_tokens or 0
        self.total_tokens += other.total_tokens or 0
        self.audio_input_tokens += other.audio_input_tokens or 0
        self.audio_output_tokens += other.audio_output_tokens or 0
        self.audio_total_tokens += other.audio_total_tokens or 0
        self.cache_read_tokens += other.cache_read_tokens or 0
        self.cache_write_tokens += other.cache_write_tokens or 0
        self.reasoning_tokens += other.reasoning_tokens or 0

        # Merge provider_metrics (sum numeric values, keep latest for others)
        if other.provider_metrics is not None:
            if self.provider_metrics is None:
                self.provider_metrics = {}
            for k, v in other.provider_metrics.items():
                if (
                    k in self.provider_metrics
                    and isinstance(v, (int, float))
                    and isinstance(self.provider_metrics[k], (int, float))
                ):
                    self.provider_metrics[k] += v
                else:
                    self.provider_metrics[k] = v

    def to_dict(self) -> Dict[str, Any]:
        metrics_dict = asdict(self)
        return {
            k: v
            for k, v in metrics_dict.items()
            if v is not None
            and (k == "cost" or not isinstance(v, int) or v != 0)
            and (not isinstance(v, dict) or len(v) > 0)
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ModelMetrics":
        valid = {f.name for f in dc_fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in valid})


# ---------------------------------------------------------------------------
# Tool Call Metrics
# ---------------------------------------------------------------------------


@dataclass
class ToolCallMetrics:
    """Metrics for tool execution - only time-related fields."""

    timer: Optional[Timer] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    duration: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        metrics_dict = asdict(self)
        metrics_dict.pop("timer", None)
        return {k: v for k, v in metrics_dict.items() if v is not None and (not isinstance(v, int) or v != 0)}

    def start_timer(self):
        """Start the timer and record start time."""
        if self.timer is None:
            self.timer = Timer()
        self.timer.start()
        if self.start_time is None:
            self.start_time = time()

    def stop_timer(self, set_duration: bool = True):
        """Stop the timer and record end time."""
        if self.timer is not None:
            self.timer.stop()
            if set_duration:
                self.duration = self.timer.elapsed
        if self.end_time is None:
            self.end_time = time()

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ToolCallMetrics":
        """Create ToolCallMetrics from dict, handling ISO format strings for start_time and end_time."""
        from datetime import datetime

        metrics_data = data.copy()

        for field_name in ("start_time", "end_time"):
            if field_name in metrics_data and isinstance(metrics_data[field_name], str):
                try:
                    metrics_data[field_name] = datetime.fromisoformat(metrics_data[field_name]).timestamp()
                except (ValueError, AttributeError):
                    try:
                        metrics_data[field_name] = float(metrics_data[field_name])
                    except (ValueError, TypeError):
                        metrics_data[field_name] = None

        valid_fields = {f.name for f in dc_fields(cls)}
        metrics_data = {k: v for k, v in metrics_data.items() if k in valid_fields}
        return cls(**metrics_data)


# ---------------------------------------------------------------------------
# Message Metrics
# ---------------------------------------------------------------------------


@dataclass
class MessageMetrics(BaseMetrics):
    """Message-level metrics — token counts and timing. Used by Message.metrics."""

    _from_local_cache = False

    timer: Optional[Timer] = None
    duration: Optional[float] = None
    time_to_first_token: Optional[float] = None
    # Transit field: set by providers, consumed by accumulate_model_metrics → ModelMetrics
    provider_metrics: Optional[Dict[str, Any]] = None
    cost_source: Optional[str] = None
    priced_calls: int = 0
    unpriced_calls: int = 0

    def to_dict(self) -> Dict[str, Any]:
        metrics_dict = asdict(self)
        metrics_dict.pop("timer", None)
        return {
            k: v
            for k, v in metrics_dict.items()
            if v is not None
            and (k == "cost" or not isinstance(v, int) or v != 0)
            and (not isinstance(v, dict) or len(v) > 0)
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MessageMetrics":
        valid = {f.name for f in dc_fields(cls)} - {"timer"}
        return cls(**{k: v for k, v in data.items() if k in valid})

    def __add__(self, other: "MessageMetrics") -> "MessageMetrics":
        result = MessageMetrics(
            input_tokens=self.input_tokens + getattr(other, "input_tokens", 0),
            output_tokens=self.output_tokens + getattr(other, "output_tokens", 0),
            total_tokens=self.total_tokens + getattr(other, "total_tokens", 0),
            audio_input_tokens=self.audio_input_tokens + getattr(other, "audio_input_tokens", 0),
            audio_output_tokens=self.audio_output_tokens + getattr(other, "audio_output_tokens", 0),
            audio_total_tokens=self.audio_total_tokens + getattr(other, "audio_total_tokens", 0),
            cache_read_tokens=self.cache_read_tokens + getattr(other, "cache_read_tokens", 0),
            cache_write_tokens=self.cache_write_tokens + getattr(other, "cache_write_tokens", 0),
            reasoning_tokens=self.reasoning_tokens + getattr(other, "reasoning_tokens", 0),
        )
        result._merge_cost(other, base=self)
        # Sum duration
        self_duration = self.duration
        other_duration = getattr(other, "duration", None)
        if self_duration is not None and other_duration is not None:
            result.duration = self_duration + other_duration
        elif self_duration is not None:
            result.duration = self_duration
        elif other_duration is not None:
            result.duration = other_duration
        # Preserve timer from self
        if self.timer is not None:
            result.timer = self.timer
        # Keep first non-None TTFT
        self_ttft = self.time_to_first_token
        other_ttft = getattr(other, "time_to_first_token", None)
        if self_ttft is not None:
            result.time_to_first_token = self_ttft
        elif other_ttft is not None:
            result.time_to_first_token = other_ttft
        # Merge provider_metrics (sum numeric values, keep latest for others)
        self_provider_metrics = self.provider_metrics
        other_provider_metrics = getattr(other, "provider_metrics", None)
        if self_provider_metrics is not None or other_provider_metrics is not None:
            merged_pm: Dict[str, Any] = {}
            if self_provider_metrics:
                merged_pm.update(self_provider_metrics)
            if other_provider_metrics:
                for k, v in other_provider_metrics.items():
                    if k in merged_pm and isinstance(v, (int, float)) and isinstance(merged_pm[k], (int, float)):
                        merged_pm[k] += v
                    else:
                        merged_pm[k] = v
            result.provider_metrics = merged_pm
        return result

    def _with_stream_delta(self, delta: "MessageMetrics") -> "MessageMetrics":
        """Combine fragments of one request before selecting a context tier and counting it."""
        combined = self + delta
        if not (
            self.priced_calls
            or self.unpriced_calls
            or self.total_tokens
            or self.input_tokens
            or self.output_tokens
            or self.cost is not None
        ) and (delta.priced_calls or delta.unpriced_calls):
            return combined
        # Provider cost fragments are additive. Discard any per-fragment estimates.
        amounts = [u.cost for u in (self, delta) if u.cost_source != "estimated" and u.cost is not None]
        combined.cost = sum(amounts) if amounts else None
        combined.cost_source = None
        combined.priced_calls = combined.unpriced_calls = 0
        return combined

    def __radd__(self, other: Any) -> "MessageMetrics":
        if other == 0:
            return self
        return self + other

    def start_timer(self):
        if self.timer is None:
            self.timer = Timer()
        self.timer.start()

    def stop_timer(self, set_duration: bool = True):
        if self.timer is not None:
            self.timer.stop()
            if set_duration:
                self.duration = self.timer.elapsed

    def set_time_to_first_token(self):
        if self.timer is not None and self.time_to_first_token is None:
            self.time_to_first_token = self.timer.elapsed


# ---------------------------------------------------------------------------
# Run Metrics
# ---------------------------------------------------------------------------


@dataclass
class RunMetrics(BaseMetrics):
    """Run-level metrics with per-model breakdown.

    Used by RunOutput.metrics and TeamRunOutput.metrics.
    """

    timer: Optional[Timer] = None
    time_to_first_token: Optional[float] = None
    duration: Optional[float] = None

    # Per-model metrics breakdown
    # Keys: "model", "output_model", "memory_model", "eval_model", etc.
    # Values: List of ModelMetrics (one per unique provider+id)
    details: Optional[Dict[str, List[ModelMetrics]]] = None

    # Any additional metrics (e.g., eval_duration)
    additional_metrics: Optional[Dict[str, Any]] = None
    cost_source: Optional[str] = None
    priced_calls: int = 0
    unpriced_calls: int = 0

    # Member rows already included in a completed team run, including nested teams.
    member_run_ids: Optional[List[str]] = None

    def __post_init__(self) -> None:
        # A function step can pass through a live run's metrics without its
        # output. Aggregated and serialized metrics have no implicit owner.
        self._run_id: Optional[str] = None

    @classmethod
    def _start(cls, run_id: Optional[str]) -> "RunMetrics":
        metrics = cls()
        metrics._run_id = run_id
        metrics.start_timer()
        return metrics

    def to_dict(self) -> Dict[str, Any]:
        metrics_dict = asdict(self)
        metrics_dict.pop("timer", None)
        # Convert details dicts properly
        if metrics_dict.get("details") is not None:
            details_dict = {}
            valid_model_metrics_fields = {f.name for f in dc_fields(ModelMetrics)}
            for model_type, model_metrics_list in metrics_dict["details"].items():
                details_dict[model_type] = [
                    {
                        k: v
                        for k, v in model_metric.items()
                        if k in valid_model_metrics_fields
                        and v is not None
                        and (k == "cost" or not isinstance(v, int) or v != 0)
                    }
                    for model_metric in model_metrics_list
                ]
            metrics_dict["details"] = details_dict
        return {
            k: v
            for k, v in metrics_dict.items()
            if v is not None
            and (k == "cost" or not isinstance(v, int) or v != 0)
            and (not isinstance(v, (dict, list)) or len(v) > 0)
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RunMetrics":
        """Create RunMetrics from a dict, filtering to valid fields and converting details."""
        valid = {f.name for f in dc_fields(cls)} - {"timer"}
        filtered = {k: v for k, v in data.items() if k in valid}
        # Convert details dicts to ModelMetrics objects
        if "details" in filtered and filtered["details"] is not None:
            converted_details: Dict[str, List[ModelMetrics]] = {}
            for model_type, model_metrics_list in filtered["details"].items():
                converted_details[model_type] = [
                    ModelMetrics.from_dict(model_metric) if isinstance(model_metric, dict) else model_metric
                    for model_metric in model_metrics_list
                ]
            filtered["details"] = converted_details
        return cls(**filtered)

    def __add__(self, other: "RunMetrics") -> "RunMetrics":
        result = RunMetrics(
            input_tokens=self.input_tokens + getattr(other, "input_tokens", 0),
            output_tokens=self.output_tokens + getattr(other, "output_tokens", 0),
            total_tokens=self.total_tokens + getattr(other, "total_tokens", 0),
            audio_input_tokens=self.audio_input_tokens + getattr(other, "audio_input_tokens", 0),
            audio_output_tokens=self.audio_output_tokens + getattr(other, "audio_output_tokens", 0),
            audio_total_tokens=self.audio_total_tokens + getattr(other, "audio_total_tokens", 0),
            cache_read_tokens=self.cache_read_tokens + getattr(other, "cache_read_tokens", 0),
            cache_write_tokens=self.cache_write_tokens + getattr(other, "cache_write_tokens", 0),
            reasoning_tokens=self.reasoning_tokens + getattr(other, "reasoning_tokens", 0),
        )
        if self.member_run_ids or getattr(other, "member_run_ids", None):
            result.member_run_ids = list(
                dict.fromkeys((self.member_run_ids or []) + (getattr(other, "member_run_ids", None) or []))
            )
        # Preserve timer from self
        if self.timer is not None:
            result.timer = self.timer

        # Merge details — aggregate by (model_type, provider, id)
        self_details = self.details
        other_details = getattr(other, "details", None)
        if self_details or other_details:
            lookup: Dict[str, Dict[Tuple[str, str, Tuple[str, ...]], ModelMetrics]] = {}

            for source_details in (self_details, other_details):
                if source_details:
                    for model_type, model_metrics_list in source_details.items():
                        if model_type not in lookup:
                            lookup[model_type] = {}
                        for mm in model_metrics_list:
                            key = (mm.provider, mm.id, tuple(mm.child_run_ids or ()))
                            if key in lookup[model_type]:
                                lookup[model_type][key].accumulate(mm)
                            else:
                                lookup[model_type][key] = ModelMetrics.from_dict(mm.to_dict())

            result.details = {model_type: list(entries.values()) for model_type, entries in lookup.items()}

        # Sum durations
        self_duration = self.duration
        other_duration = getattr(other, "duration", None)
        if self_duration is not None and other_duration is not None:
            result.duration = self_duration + other_duration
        elif self_duration is not None:
            result.duration = self_duration
        elif other_duration is not None:
            result.duration = other_duration

        # Keep earliest TTFT
        self_ttft = self.time_to_first_token
        other_ttft = getattr(other, "time_to_first_token", None)
        if self_ttft is not None and other_ttft is not None:
            result.time_to_first_token = min(self_ttft, other_ttft)
        elif self_ttft is not None:
            result.time_to_first_token = self_ttft
        elif other_ttft is not None:
            result.time_to_first_token = other_ttft

        result._merge_cost(other, base=self)

        # Merge additional_metrics (sum numeric values, keep latest for others)
        self_am = self.additional_metrics
        other_am = getattr(other, "additional_metrics", None)
        if self_am is not None or other_am is not None:
            result.additional_metrics = {}
            if self_am:
                result.additional_metrics.update(self_am)
            if other_am:
                for k, v in other_am.items():
                    if (
                        k in result.additional_metrics
                        and isinstance(v, (int, float))
                        and isinstance(result.additional_metrics[k], (int, float))
                    ):
                        result.additional_metrics[k] += v
                    else:
                        result.additional_metrics[k] = v

        return result

    def __radd__(self, other: Any) -> "RunMetrics":
        if other == 0:
            return self
        return self + other

    def start_timer(self):
        if self.timer is None:
            self.timer = Timer()
        self.timer.start()

    def resume_timer(self, created_at: Optional[int] = None):
        """Start the timer again for a run that continues, so its duration runs from the run's start to its end.

        A run continued in the process that started it keeps its timer. A run read back has no timer, so it counts
        from created_at, which is in whole seconds.
        """
        if self.timer is not None and self.timer.start_time is not None:
            # Running again: the timer measures from the run's start up to now
            self.timer.end_time = None
            self.timer.elapsed_time = None
            return
        self.timer = Timer()
        self.timer.start()
        if created_at is not None and self.timer.start_time is not None:
            self.timer.start_time -= max(time() - created_at, 0)

    def stop_timer(self, set_duration: bool = True):
        if self.timer is not None:
            self.timer.stop()
            if set_duration:
                self.duration = self.timer.elapsed

    def set_time_to_first_token(self):
        if self.timer is not None and self.time_to_first_token is None:
            self.time_to_first_token = self.timer.elapsed


# ---------------------------------------------------------------------------
# Session metrics – aggregated across runs
# ---------------------------------------------------------------------------


@dataclass
class SessionMetrics(BaseMetrics):
    """Session-level aggregated metrics across runs.

    details has the same type as RunMetrics.details: Dict[str, List[ModelMetrics]].
    Tokens in each ModelMetrics entry are summed across all runs.
    """

    # Same type as RunMetrics.details — Dict keyed by model type
    details: Optional[Dict[str, List[ModelMetrics]]] = None

    # Carried from runs
    additional_metrics: Optional[Dict[str, Any]] = None
    cost_source: Optional[str] = None
    priced_calls: int = 0
    unpriced_calls: int = 0

    def to_dict(self) -> Dict[str, Any]:
        metrics_dict = asdict(self)
        if metrics_dict.get("details") is not None:
            valid_model_metrics_fields = {f.name for f in dc_fields(ModelMetrics)}
            details_dict = {}
            for model_type, model_metrics_list in metrics_dict["details"].items():
                details_dict[model_type] = [
                    {
                        k: v
                        for k, v in model_metric.items()
                        if k in valid_model_metrics_fields
                        and v is not None
                        and (k == "cost" or not isinstance(v, int) or v != 0)
                    }
                    for model_metric in model_metrics_list
                ]
            metrics_dict["details"] = details_dict
        return {
            k: v
            for k, v in metrics_dict.items()
            if v is not None
            and (k == "cost" or not isinstance(v, int) or v != 0)
            and (not isinstance(v, (dict, list)) or len(v) > 0)
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SessionMetrics":
        """Create SessionMetrics from a dict, converting details dicts to ModelMetrics objects."""
        valid = {f.name for f in dc_fields(cls)}
        filtered = {k: v for k, v in data.items() if k in valid}

        if "details" in filtered and filtered["details"] is not None:
            details_raw = filtered["details"]
            if isinstance(details_raw, dict):
                converted: Dict[str, List[ModelMetrics]] = {}
                for model_type, model_metrics_list in details_raw.items():
                    if isinstance(model_metrics_list, list):
                        converted[model_type] = [
                            ModelMetrics.from_dict(model_metric) if isinstance(model_metric, dict) else model_metric
                            for model_metric in model_metrics_list
                        ]
                filtered["details"] = converted if converted else None
            else:
                filtered.pop("details", None)

        return cls(**filtered)

    def accumulate_from_run(self, run_metrics: "RunMetrics") -> None:
        """Accumulate run-level RunMetrics into this SessionMetrics."""
        # Accumulate token metrics
        self._merge_cost(run_metrics)
        self.input_tokens += run_metrics.input_tokens
        self.output_tokens += run_metrics.output_tokens
        self.total_tokens += run_metrics.total_tokens
        self.audio_input_tokens += run_metrics.audio_input_tokens
        self.audio_output_tokens += run_metrics.audio_output_tokens
        self.audio_total_tokens += run_metrics.audio_total_tokens
        self.cache_read_tokens += run_metrics.cache_read_tokens
        self.cache_write_tokens += run_metrics.cache_write_tokens
        self.reasoning_tokens += run_metrics.reasoning_tokens

        # Merge additional_metrics (sum numeric values, keep latest for others)
        if run_metrics.additional_metrics is not None:
            if self.additional_metrics is None:
                self.additional_metrics = {}
            for k, v in run_metrics.additional_metrics.items():
                if (
                    k in self.additional_metrics
                    and isinstance(v, (int, float))
                    and isinstance(self.additional_metrics[k], (int, float))
                ):
                    self.additional_metrics[k] += v
                else:
                    self.additional_metrics[k] = v

        # Merge per-model details: Dict[str, List[ModelMetrics]] -> Dict[str, List[ModelMetrics]]
        if run_metrics.details:
            if self.details is None:
                self.details = {}

            for model_type, model_metrics_list in run_metrics.details.items():
                if model_type not in self.details:
                    self.details[model_type] = []
                existing_list = self.details[model_type]

                for model_metrics in model_metrics_list:
                    # Find existing entry by (provider, id)
                    found = False
                    for existing in existing_list:
                        if existing.provider == model_metrics.provider and existing.id == model_metrics.id:
                            existing.accumulate(model_metrics)
                            found = True
                            break
                    if not found:
                        # Create a copy so we don't alias the run-level entry
                        entry = ModelMetrics.from_dict(model_metrics.to_dict())
                        entry.child_run_ids = None
                        existing_list.append(entry)

    def __add__(self, other: "SessionMetrics") -> "SessionMetrics":
        """Sum two SessionMetrics objects."""

        # Merge details dicts — aggregate by (model_type, provider, id)
        merged_details: Optional[Dict[str, List[ModelMetrics]]] = None
        other_details = getattr(other, "details", None)
        if self.details or other_details:
            # Build lookup: model_type -> (provider, id) -> ModelMetrics
            lookup: Dict[str, Dict[Tuple[str, str], ModelMetrics]] = {}

            for source_details in (self.details, other_details):
                if source_details:
                    for model_type, model_metrics_list in source_details.items():
                        if model_type not in lookup:
                            lookup[model_type] = {}
                        for mm in model_metrics_list:
                            key = (mm.provider, mm.id)
                            if key in lookup[model_type]:
                                lookup[model_type][key].accumulate(mm)
                            else:
                                lookup[model_type][key] = ModelMetrics.from_dict(mm.to_dict())

            merged_details = {mt: list(entries.values()) for mt, entries in lookup.items()}

        # Merge additional_metrics (sum numeric values, keep latest for others)
        merged_am = None
        other_am = getattr(other, "additional_metrics", None)
        if self.additional_metrics is not None or other_am is not None:
            merged_am = {}
            if self.additional_metrics:
                merged_am.update(self.additional_metrics)
            if other_am:
                for k, v in other_am.items():
                    if k in merged_am and isinstance(v, (int, float)) and isinstance(merged_am[k], (int, float)):
                        merged_am[k] += v
                    else:
                        merged_am[k] = v

        result = SessionMetrics(
            input_tokens=self.input_tokens + getattr(other, "input_tokens", 0),
            output_tokens=self.output_tokens + getattr(other, "output_tokens", 0),
            total_tokens=self.total_tokens + getattr(other, "total_tokens", 0),
            audio_input_tokens=self.audio_input_tokens + getattr(other, "audio_input_tokens", 0),
            audio_output_tokens=self.audio_output_tokens + getattr(other, "audio_output_tokens", 0),
            audio_total_tokens=self.audio_total_tokens + getattr(other, "audio_total_tokens", 0),
            cache_read_tokens=self.cache_read_tokens + getattr(other, "cache_read_tokens", 0),
            cache_write_tokens=self.cache_write_tokens + getattr(other, "cache_write_tokens", 0),
            reasoning_tokens=self.reasoning_tokens + getattr(other, "reasoning_tokens", 0),
            details=merged_details,
            additional_metrics=merged_am,
        )
        result._merge_cost(other, base=self)
        return result

    def __radd__(self, other: Any) -> "SessionMetrics":
        if other == 0:
            return self
        return self + other


# ---------------------------------------------------------------------------
# Accumulation helpers
# ---------------------------------------------------------------------------


def accumulate_model_metrics(
    model_response: "ModelResponse",
    model: "Union[Model, DecisionModel]",
    model_type: "Union[ModelType, str]",
    run_metrics: Optional[RunMetrics] = None,
) -> None:
    """Accumulate metrics from a model response into run_metrics.

    Finds or creates a ModelMetrics entry in details[model_type] by (provider, id).
    Sums tokens into the existing entry if found, otherwise creates a new one.
    Also accumulates top-level token counts and cost.
    """
    if (
        run_metrics is None
        or model_response.response_usage is None
        or getattr(model_response.response_usage, "_from_local_cache", False) is True
    ):
        return

    usage = model_response.response_usage

    from agno.models._tool_metrics import _active
    from agno.pricing import _price_model_usage

    # A helper such as follow-up generation already has a named owner.
    collector = _active.get()
    if collector is not None:
        message = collector.message_requests.pop(id(usage), None)
        collector.requests.pop(message[1] if message else id(usage), None)
    _price_model_usage(model, usage)
    _accumulate_usage(run_metrics, usage, model.get_provider(), model.id, model_type)


def _accumulate_usage(
    metrics: RunMetrics, usage: MessageMetrics, model_provider: str, model_id: str, model_type: Union[ModelType, str]
) -> None:
    """Merge a single priced request, including embedding requests without a Model."""
    if metrics.details is None:
        metrics.details = {}

    # Coerce token values
    input_tokens = usage.input_tokens or 0
    output_tokens = usage.output_tokens or 0
    total_tokens = usage.total_tokens or 0
    audio_input_tokens = usage.audio_input_tokens or 0
    audio_output_tokens = usage.audio_output_tokens or 0
    audio_total_tokens = usage.audio_total_tokens or 0
    cache_read_tokens = usage.cache_read_tokens or 0
    cache_write_tokens = usage.cache_write_tokens or 0
    reasoning_tokens = usage.reasoning_tokens or 0

    metrics._merge_cost(usage)
    # Create ModelMetrics entry
    model_metrics = ModelMetrics(
        id=model_id,
        provider=model_provider,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        audio_input_tokens=audio_input_tokens,
        audio_output_tokens=audio_output_tokens,
        audio_total_tokens=audio_total_tokens,
        cache_read_tokens=cache_read_tokens,
        cache_write_tokens=cache_write_tokens,
        reasoning_tokens=reasoning_tokens,
        cost=usage.cost,
        cost_source=usage.cost_source,
        priced_calls=usage.priced_calls,
        unpriced_calls=usage.unpriced_calls,
        provider_metrics=usage.provider_metrics,
    )

    # Find-and-add by (provider, id), or append new entry
    _model_type_key = model_type.value if isinstance(model_type, ModelType) else model_type
    entries = metrics.details.get(_model_type_key)
    if entries is None:
        metrics.details[_model_type_key] = [model_metrics]
    else:
        for entry in entries:
            if entry.id == model_id and entry.provider == model_provider and not entry.child_run_ids:
                entry.accumulate(model_metrics)
                break
        else:
            entries.append(model_metrics)

    # Accumulate top-level token counts
    metrics.input_tokens += input_tokens
    metrics.output_tokens += output_tokens
    metrics.total_tokens += total_tokens
    metrics.audio_input_tokens += audio_input_tokens
    metrics.audio_output_tokens += audio_output_tokens
    metrics.audio_total_tokens += audio_total_tokens
    metrics.cache_read_tokens += cache_read_tokens
    metrics.cache_write_tokens += cache_write_tokens
    metrics.reasoning_tokens += reasoning_tokens


def accumulate_tool_loop_metrics(
    messages: "List[Message]",
    model: "Model",
    model_type: "Union[ModelType, str]",
    run_metrics: Optional[RunMetrics] = None,
) -> None:
    """Accumulate every model call of a tool loop, one per assistant message it added, into run_metrics."""
    if run_metrics is None:
        return

    from agno.models.response import ModelResponse

    for message in messages:
        if message.role == "assistant" and (
            message.metrics.total_tokens or message.metrics.priced_calls or message.metrics.unpriced_calls
        ):
            accumulate_model_metrics(ModelResponse(response_usage=message.metrics), model, model_type, run_metrics)


def _accumulate_reasoning_metrics(response: Any, run_metrics: Optional[RunMetrics]) -> None:
    """Both completed events and run outputs identify the reasoning agent's stored run."""
    accumulate_eval_metrics(
        getattr(response, "metrics", None),
        run_metrics,
        prefix="reasoning",
        child_run_id=getattr(response, "run_id", None),
    )


def accumulate_eval_metrics(
    eval_metrics: Optional[RunMetrics] = None,
    run_metrics: Optional[RunMetrics] = None,
    prefix: str = "eval",
    *,
    child_run_id: Optional[str] = None,
) -> None:
    """Accumulate child agent/eval metrics into run_metrics.

    Merges a child agent's metrics under "{prefix}_model" keys in details.
    """
    if run_metrics is None or eval_metrics is None:
        return

    from agno.models._tool_metrics import _active

    # A reasoning or evaluation agent attributed here already belongs to its parent.
    collector = _active.get()
    if collector is not None:
        collector.children.pop(id(eval_metrics), None)

    if run_metrics.details is None:
        run_metrics.details = {}

    # Copy over model details under "{prefix}_<model_type>" keys
    if eval_metrics.details:
        for model_type, model_metrics_list in eval_metrics.details.items():
            prefixed_key = f"{prefix}_{model_type}" if not model_type.startswith(f"{prefix}_") else model_type
            if prefixed_key not in run_metrics.details:
                run_metrics.details[prefixed_key] = []

            # Find-and-add by (provider, id) into the prefixed list
            for mm in model_metrics_list:
                owners = [child_run_id, *(mm.child_run_ids or [])] if child_run_id else mm.child_run_ids
                found = False
                for existing in run_metrics.details[prefixed_key]:
                    if existing.provider == mm.provider and existing.id == mm.id and existing.child_run_ids == owners:
                        existing.accumulate(mm)
                        found = True
                        break
                if not found:
                    entry = ModelMetrics.from_dict(mm.to_dict())
                    entry.child_run_ids = owners
                    run_metrics.details[prefixed_key].append(entry)

    run_metrics._merge_cost(eval_metrics)
    # Accumulate top-level token counts
    run_metrics.input_tokens += eval_metrics.input_tokens
    run_metrics.output_tokens += eval_metrics.output_tokens
    run_metrics.total_tokens += eval_metrics.total_tokens
    run_metrics.audio_input_tokens += eval_metrics.audio_input_tokens
    run_metrics.audio_output_tokens += eval_metrics.audio_output_tokens
    run_metrics.audio_total_tokens += eval_metrics.audio_total_tokens
    run_metrics.cache_read_tokens += eval_metrics.cache_read_tokens
    run_metrics.cache_write_tokens += eval_metrics.cache_write_tokens
    run_metrics.reasoning_tokens += eval_metrics.reasoning_tokens

    # Track eval duration separately
    if prefix == "eval" and eval_metrics.duration is not None:
        if run_metrics.additional_metrics is None:
            run_metrics.additional_metrics = {}
        existing = run_metrics.additional_metrics.get("eval_duration", 0)
        run_metrics.additional_metrics["eval_duration"] = existing + eval_metrics.duration


def merge_background_metrics(
    run_metrics: Optional[RunMetrics],
    background_metrics: "Sequence[Optional[RunMetrics]]",
) -> None:
    """Merge the metrics of a child or background run into run_metrics on the main thread.

    Each background task (memory, learning) accumulates metrics into its
    own isolated RunMetrics collector. After all tasks complete, this function
    merges those collectors into the real run_metrics — avoiding concurrent
    mutation of shared state.
    """
    if run_metrics is None:
        return

    for bg_metrics in background_metrics:
        if bg_metrics is None:
            continue

        metrics = run_metrics

        metrics._merge_cost(bg_metrics)
        # Accumulate top-level token counts
        metrics.input_tokens += bg_metrics.input_tokens
        metrics.output_tokens += bg_metrics.output_tokens
        metrics.total_tokens += bg_metrics.total_tokens
        metrics.audio_input_tokens += bg_metrics.audio_input_tokens
        metrics.audio_output_tokens += bg_metrics.audio_output_tokens
        metrics.audio_total_tokens += bg_metrics.audio_total_tokens
        metrics.cache_read_tokens += bg_metrics.cache_read_tokens
        metrics.cache_write_tokens += bg_metrics.cache_write_tokens
        metrics.reasoning_tokens += bg_metrics.reasoning_tokens

        # Merge per-model details
        if bg_metrics.details:
            if metrics.details is None:
                metrics.details = {}
            for model_type, model_metrics_list in bg_metrics.details.items():
                if model_type not in metrics.details:
                    metrics.details[model_type] = []
                for mm in model_metrics_list:
                    found = False
                    for existing in metrics.details[model_type]:
                        if existing.provider == mm.provider and existing.id == mm.id:
                            existing.accumulate(mm)
                            found = True
                            break
                    if not found:
                        metrics.details[model_type].append(ModelMetrics.from_dict(mm.to_dict()))

        # Merge additional_metrics (sum numeric values, keep latest for others)
        if bg_metrics.additional_metrics:
            if metrics.additional_metrics is None:
                metrics.additional_metrics = {}
            for k, v in bg_metrics.additional_metrics.items():
                if (
                    k in metrics.additional_metrics
                    and isinstance(v, (int, float))
                    and isinstance(metrics.additional_metrics[k], (int, float))
                ):
                    metrics.additional_metrics[k] += v
                else:
                    metrics.additional_metrics[k] = v
