"""Eval suite runner: declare `Case`s, run them with `run_cases`/`arun_cases`, ship a CLI with `cli`.

A `Case` is one input to one agent or team plus optional checks (`AgentAsJudgeEval` via
`criteria`, `ReliabilityEval` via `expected_tool_calls`). The runner executes the
selected cases sequentially on a single event loop and returns a `SuiteResult`
whose `to_dict()` payload is a stable contract for CI consumers.

The runner performs no console I/O: presentation flows through the
`on_case_start` / `on_run_event` / `on_case_end` hooks. `cli()` (and its async
twin `acli()`) is a pure consumer of that public API.
"""

import asyncio
import json
import time
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from functools import partial
from inspect import isawaitable, iscoroutine, iscoroutinefunction, signature
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Awaitable,
    Callable,
    Dict,
    List,
    Literal,
    Mapping,
    Optional,
    Sequence,
    Tuple,
    Union,
    cast,
    overload,
)
from uuid import uuid4

from agno.agent import Agent
from agno.db.base import AsyncBaseDb, BaseDb
from agno.eval._observations import RetrievalExpectation, _judge_usage, _measure, _Stream
from agno.eval._report import Metadata, resolve_metadata, resource_id
from agno.eval.agent_as_judge import _DEFAULT_JUDGE_MODEL_ID, AgentAsJudgeEval
from agno.eval.comparison import SuiteComparison, compare_runs, suite_manifest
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
from agno.eval.reliability import ReliabilityEval
from agno.eval.search import SearchCase, _positive, _tags
from agno.filters import FilterExpr
from agno.knowledge import Knowledge
from agno.knowledge.page import SearchUnavailable
from agno.knowledge.page.context import _observations, _PageObservation
from agno.metrics import RunMetrics, accumulate_eval_metrics
from agno.models.base import Model
from agno.models.message import Message
from agno.models.utils import get_model
from agno.run.agent import RunErrorEvent, RunOutput, RunOutputEvent
from agno.run.base import RunStatus
from agno.run.team import RunErrorEvent as TeamRunErrorEvent
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowErrorEvent
from agno.scorer.base import Score, Scorer
from agno.scorer.judge import JudgeScorer, _EvidenceError, _JudgeCall
from agno.team.team import Team
from agno.tools._mocks import SearchOutage, ToolMocks, active_mocks, active_outage
from agno.utils.log import log_debug
from agno.utils.message import get_text_from_message
from agno.utils.serialize import json_serializer, to_json_types

if TYPE_CHECKING:
    from rich.console import Console
    from rich.status import Status
    from typing_extensions import TypedDict, Unpack

    from agno.eval.repeat import RepeatedResult
    from agno.eval.search import SearchEval

    class _SuiteOptions(TypedDict, total=False):
        agent: Optional[Agent]
        team: Optional[Team]
        name: Optional[str]
        tag: Optional[str]

    class _CaseOptions(TypedDict, total=False):
        tag: Optional[str]
        name: Optional[str]
        default_timeout: int
        judge_model: Optional[Model]
        db: Optional[Union[BaseDb, AsyncBaseDb]]
        on_case_start: Optional[Callable[["Case"], None]]
        on_case_end: Optional[Callable[["Case", "CaseResult"], None]]
        on_run_event: Optional[Callable[["Case", RunOutputEvent], None]]


__all__ = [
    "Case",
    "CaseResult",
    "ScorerResult",
    "EvalSuite",
    "JudgeMode",
    "SuiteResult",
    "acli",
    "arun_cases",
    "cli",
    "run_cases",
]


class JudgeMode(str, Enum):
    """How the judge grades a Case's answer. A str-enum whose values match AgentAsJudgeEval's
    scoring_strategy; the equal string (e.g. "numeric") is accepted too."""

    BINARY = "binary"  # a pass/fail verdict
    NUMERIC = "numeric"  # a 1-10 score, passes when it meets judge_threshold


@dataclass(frozen=True)
class Case:
    """An input and its checks. An EvalSuite can supply the agent or team and shared checks."""

    name: str
    # The run input: a str, or a Message, e.g. to attach an image by url or filepath to the turn.
    input: Union[str, Message]
    # Retain the released positional order, including setup, teardown and scorer.
    agent: Optional[Agent] = None
    team: Optional[Team] = None
    tags: Sequence[str] = ()
    # Per-case timeout in seconds; falls back to the runner's default_timeout
    timeout_seconds: Optional[int] = None

    # Judge check - set `criteria` to enable AgentAsJudgeEval. Verdict is binary pass/fail by
    # default; set judge_mode=JudgeMode.NUMERIC for a 1-10 score gated on judge_threshold.
    criteria: Optional[str] = None
    # Per-case judge model override; falls back to the runner's judge_model=,
    # then AgentAsJudgeEval's default
    judge_model: Optional[Union[str, Model]] = None
    # Judge scoring mode. BINARY is a pass/fail verdict; NUMERIC grades 1-10 and passes when the
    # score meets judge_threshold.
    judge_mode: JudgeMode = JudgeMode.BINARY
    # Pass bar for numeric scoring (1-10); read only when judge_mode is NUMERIC.
    judge_threshold: int = 7

    # Reliability check - set `expected_tool_calls` to enable ReliabilityEval.
    expected_tool_calls: Optional[Tuple[str, ...]] = None
    allow_additional_tool_calls: bool = True

    # Lifecycle hooks. setup runs before the run (outside the timeout); its return
    # value ("context") is passed to teardown. teardown always runs once setup has
    # completed (pass, fail, error, timeout) and receives (context, result) so it can
    # inspect result.error / result.timed_out. Sync callables run via
    # asyncio.to_thread; async callables are awaited. A required session_id
    # parameter lets setup seed earlier turns in this case's actual session.
    setup: Optional[Callable[..., Any]] = None
    teardown: Optional[Callable[[Any, "CaseResult"], Any]] = None

    scorer: Optional[Scorer] = None
    expected: Any = None

    # Run arguments - the session, user, state, dependencies, metadata and knowledge filters of
    # the run, forwarded as-is except session_state and dependencies, which are copied per run. session_id runs the
    # case in that session instead of a generated one, e.g. to continue the turns its setup ran;
    # the suite never clears it.
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    session_state: Optional[Dict[str, Any]] = None
    dependencies: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None
    knowledge_filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None

    scorers: Sequence[Scorer] = ()
    short_circuit: Optional[bool] = None
    mock_tools: Mapping[str, Any] = field(default_factory=dict, repr=False)
    allow_unmocked_tools: Optional[bool] = None
    # Simulate a search outage on all local knowledge or just one instance.
    mock_search: Optional[Union[SearchUnavailable, Tuple[Knowledge, SearchUnavailable]]] = field(
        default=None, repr=False
    )

    retrieval: Optional[RetrievalExpectation] = None

    @property
    def _checks(self) -> Sequence[Scorer]:
        # Leave the original fields intact so dataclasses.replace can change either one.
        return self.scorers if self.scorer is None else (*self.scorers, self.scorer)

    def __post_init__(self) -> None:
        if isinstance(self.judge_model, str):
            object.__setattr__(self, "judge_model", get_model(self.judge_model))
        if self.criteria is not None and not isinstance(self.criteria, str):
            raise TypeError("criteria must be text")
        if isinstance(self.tags, str):
            raise TypeError("tags must be a sequence of tag names")
        if isinstance(self.expected_tool_calls, str):
            raise TypeError("expected_tool_calls must be a sequence of tool names")
        for check in self._checks:
            if not callable(getattr(check, "ascore", None)):
                raise TypeError(f"case {self.name!r}: scorers must implement ascore(). Wrap functions in CodeScorer")
        object.__setattr__(self, "tags", _tags(self.tags))
        if self.retrieval is not None and not isinstance(self.retrieval, RetrievalExpectation):
            raise TypeError("retrieval must be a RetrievalExpectation")
        object.__setattr__(self, "scorers", tuple(self.scorers))
        if self.mock_search is not None and not isinstance(self.mock_search, SearchUnavailable):
            if not (
                isinstance(self.mock_search, tuple)
                and len(self.mock_search) == 2
                and isinstance(self.mock_search[0], Knowledge)
                and isinstance(self.mock_search[1], SearchUnavailable)
            ):
                raise TypeError("mock_search expects SearchUnavailable() or (knowledge, SearchUnavailable())")
            if self.mock_search[0].page_store is None:
                raise ValueError(f"case {self.name!r}: mock_search requires a knowledge with pages")
        if self.agent is not None and self.team is not None:
            raise ValueError(f"case {self.name!r}: provide only one of 'agent' or 'team'")
        # A raw string bypasses the JudgeMode type, so reject an unknown mode and, for NUMERIC, a
        # judge_threshold outside 1-10. Membership accepts the enum members and their equal strings.
        if self.judge_mode not in (JudgeMode.BINARY, JudgeMode.NUMERIC):
            raise ValueError(f"case {self.name!r}: judge_mode must be a JudgeMode, got {self.judge_mode!r}")
        if self.judge_mode == JudgeMode.NUMERIC and not 1 <= self.judge_threshold <= 10:
            raise ValueError(f"case {self.name!r}: judge_threshold must be 1-10, got {self.judge_threshold}")

        judges = [s for s in self._checks if isinstance(s, JudgeScorer) and s.use_case_criteria]
        if len(judges) > 1:
            raise ValueError(f"case {self.name!r}: only one judge can handle case criteria")
        if judges and self.judge_mode == JudgeMode.NUMERIC and judges[0].mode != "numeric":
            raise ValueError(f"case {self.name!r}: numeric case criteria require a numeric JudgeScorer")

        names = [_scorer_name(s) for s in self._checks]
        if self._implicit_judge:
            names.append("criteria")
        if self.expected_tool_calls:
            names.append("reliability")
        if len(names) != len(set(names)):
            raise ValueError(f"case {self.name!r}: duplicate scorer name, give each scorer a distinct name=")

    @property
    def _implicit_judge(self) -> bool:
        return bool(self.criteria) and not any(isinstance(s, JudgeScorer) and s.use_case_criteria for s in self._checks)

    def _validate_ready(self) -> None:
        if self.agent is None and self.team is None:
            raise ValueError(f"case {self.name!r} requires an agent or team on the case or its EvalSuite")
        if not self.criteria and not self.expected_tool_calls and not self._checks:
            raise ValueError(f"case {self.name!r} has no checks: set criteria, expected_tool_calls or scorers")


def _scorer_name(check: Scorer) -> str:
    name = getattr(check, "name", None)
    if name is None:
        return type(check).__name__
    if not isinstance(name, str) or not name.strip() or name.strip() != name:
        raise ValueError("scorer name must be nonblank without surrounding whitespace")
    return name


@dataclass(frozen=True)
class EvalSuite:
    """Reusable definitions. Selection never binds a target or copies shared checks into a case."""

    id: str
    cases: Sequence[Case]
    name: Optional[str] = None
    description: Optional[str] = None
    agent: Optional[Agent] = None
    team: Optional[Team] = None
    scorers: Sequence[Scorer] = ()
    criteria: Optional[str] = None
    judge_model: Optional[Union[str, Model]] = None
    user_id: Optional[str] = None
    timeout_seconds: Optional[int] = None
    short_circuit: bool = False
    mock_tools: Mapping[str, Any] = field(default_factory=dict, repr=False)
    allow_unmocked_tools: bool = True
    metrics: Sequence[Metric] = ()

    def __post_init__(self) -> None:
        if isinstance(self.judge_model, str):
            object.__setattr__(self, "judge_model", get_model(self.judge_model))
        if self.agent is not None and self.team is not None:
            raise ValueError("provide at most one suite agent or team")
        object.__setattr__(self, "cases", tuple(self.cases))
        # Runs pair cases by name, so two runs selecting different cases of one name would compare unrelated questions.
        names = [c.name for c in self.cases]
        if len(names) != len(set(names)):
            raise ValueError(f"suite {self.id!r}: duplicate case name, give each case a distinct name")
        object.__setattr__(self, "metrics", tuple(self.metrics))
        for metric in self.metrics:
            if not isinstance(metric, (RankingMetric, TermCoverage, FirstText, CompletionTime, ToolCalls, Cost)):
                raise ValueError(f"unsupported suite metric: {type(metric).__name__}")
        object.__setattr__(self, "scorers", tuple(self.scorers))
        if (self.agent is not None or self.team is not None) and any(
            c.agent is not None or c.team is not None for c in self.cases
        ):
            raise ValueError("set the target on the suite or on standalone cases, not both")

    @property
    def _target(self) -> Union["EvalSuite", Case]:
        """AgentOS registers only suites with one validated target."""
        return self if self.agent is not None or self.team is not None else self.cases[0]

    def _resolve(
        self,
        *,
        tag: Optional[str] = None,
        name: Optional[str] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> Tuple[Case, ...]:
        if not self.id.strip() or self.id.strip() != self.id:
            raise ValueError("suite id must be nonblank without surrounding whitespace")
        if agent is not None and team is not None:
            raise ValueError("provide only one of agent or team")
        override = agent is not None or team is not None
        return tuple(
            replace(
                c,
                agent=agent if override else self.agent or c.agent,
                team=team if override else self.team or c.team,
                judge_model=c.judge_model if c.judge_model is not None else self.judge_model,
                user_id=c.user_id if c.user_id is not None else self.user_id,
                timeout_seconds=c.timeout_seconds if c.timeout_seconds is not None else self.timeout_seconds,
                criteria=c.criteria if c.criteria is not None else self.criteria,
                scorers=(*self.scorers, *c.scorers),
                short_circuit=c.short_circuit if c.short_circuit is not None else self.short_circuit,
                mock_tools={**self.mock_tools, **c.mock_tools},
                allow_unmocked_tools=c.allow_unmocked_tools
                if c.allow_unmocked_tools is not None
                else self.allow_unmocked_tools,
            )
            for c in self.select(tag=tag, name=name)
        )

    @overload
    def run(self, *, repeat: Literal[1] = 1, **kwargs: "Unpack[_SuiteOptions]") -> "SuiteResult": ...

    @overload
    def run(self, *, repeat: int, **kwargs: "Unpack[_SuiteOptions]") -> "Union[SuiteResult, RepeatedResult]": ...

    def run(
        self,
        *,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
        name: Optional[str] = None,
        tag: Optional[str] = None,
        repeat: int = 1,
    ) -> "Union[SuiteResult, RepeatedResult]":
        """Run this suite or a subset with an optional one-run replacement target."""
        return asyncio.run(self.arun(agent=agent, team=team, name=name, tag=tag, repeat=repeat))

    @overload
    async def arun(self, *, repeat: Literal[1] = 1, **kwargs: "Unpack[_SuiteOptions]") -> "SuiteResult": ...

    @overload
    async def arun(self, *, repeat: int, **kwargs: "Unpack[_SuiteOptions]") -> "Union[SuiteResult, RepeatedResult]": ...

    async def arun(
        self,
        *,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
        name: Optional[str] = None,
        tag: Optional[str] = None,
        repeat: int = 1,
    ) -> "Union[SuiteResult, RepeatedResult]":
        """Run selected cases asynchronously. Overrides apply only to this run."""
        if _positive(repeat, "repeat") > 1:
            suite = self
            if agent is not None or team is not None:
                suite = replace(
                    self, agent=agent, team=team, cases=tuple(replace(c, agent=None, team=None) for c in self.cases)
                )
            return await arun_cases(suite, repeat=repeat, name=name, tag=tag)
        selected = self._resolve(tag=tag, name=name, agent=agent, team=team)
        if not selected:
            raise ValueError("no cases selected")
        return await _arun_selected(selected, suite=self, sampled=len(selected) < len(self.cases))

    def select(self, *, tag: Optional[str] = None, name: Optional[str] = None) -> Tuple[Case, ...]:
        """The cases a tag or case name selects."""
        return tuple(case for case in self.cases if _case_matches(case, tag=tag, name=name))

    def to_dict(self) -> Dict[str, Any]:
        """The suite as listed, without running it."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            # No run default exists until a run is started, so a case without its own timeout lists null.
            "cases": [_case_summary(case, default_timeout=None) for case in self._resolve()],
        }


@dataclass
class ScorerResult:
    name: str
    status: Literal["PASS", "FAIL", "ERROR", "SKIPPED"] = "SKIPPED"
    value: Optional[float] = None
    passed: Optional[bool] = None
    reason: Optional[str] = None
    detail: Optional[Dict[str, Any]] = None
    duration_seconds: float = 0
    model_id: Optional[str] = None


@dataclass
class CaseResult:
    """Outcome of one case, with enough evidence to debug a failure from the payload alone."""

    name: str
    tags: Tuple[str, ...]
    # Split like AccuracyEval: agent_id for an agent case, team_id for a team; the other
    # stays None.
    agent_id: Optional[str] = None
    team_id: Optional[str] = None
    # The eval session id (Case.session_id, else generated) - links the case to its stored
    # session/trace when db= is set. Empty for skipped cases: no session was created.
    session_id: str = ""
    duration_seconds: float = 0.0
    judge_passed: Optional[bool] = None  # None = check not configured
    judge_reason: Optional[str] = None  # the judge's stated reason, when available
    judge_score: Optional[int] = None  # numeric-mode score (1-10); None in binary mode
    reliability_passed: Optional[bool] = None  # None = check not configured
    output: Optional[str] = None  # response text - what the judge graded
    tools_called: Tuple[str, ...] = ()  # tool names fired during the run, in order
    timed_out: bool = False
    # True for cases the suite never ran (appended after a cancelled-run abort)
    skipped: bool = False
    # Run error, judge/reliability error, teardown error - "; "-joined
    error: Optional[str] = None
    # Raw run output - full programmatic access to content, tool calls, metrics.
    # Excluded from to_dict(). A team case stores its TeamRunOutput.
    response: Optional[Union[RunOutput, TeamRunOutput]] = None
    # Aggregate verdict of the explicit scorers.
    score: Optional[Score] = None
    # A copy of the run's metrics with the judge's added, so a run held by a cached
    # session is never changed.
    metrics: Optional[RunMetrics] = None
    # The run id of the case's agent or team run, so the case links to its run and trace.
    run_id: Optional[str] = None
    scorer_results: List[ScorerResult] = field(default_factory=list)
    mocked_tools: Tuple[str, ...] = ()
    model_id: Optional[str] = None
    trace_id: Optional[str] = None
    cancelled: bool = False
    question: Optional[str] = None
    retrieval: Dict[str, Any] = field(default_factory=dict)
    timing: Dict[str, Any] = field(default_factory=dict)
    usage: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def _skipped(cls, case: Case, status: str) -> "CaseResult":
        return cls(
            name=case.name,
            tags=tuple(case.tags),
            agent_id=_component_id(case) if case.agent is not None else None,
            team_id=_component_id(case) if case.team is not None else None,
            skipped=True,
            error=f"skipped: suite aborted after {'cancelled' if status == 'CANCELLED' else 'failed'} run",
        )

    @classmethod
    def _from_dict(cls, data: Dict[str, Any]) -> "CaseResult":
        """Restore a checkpoint without restoring live responses or touching the agent."""
        fields = {
            key: value
            for key, value in data.items()
            if key in cls.__dataclass_fields__ and key not in ("response", "score", "scorer_results", "metrics")
        }
        result = cls(**fields)
        if data.get("metrics") is not None:
            result.metrics = RunMetrics.from_dict(data["metrics"])
        if data.get("score_value") is not None:
            result.score = Score(data["score_value"], data["score_passed"], data.get("score_reason"))
        result.scorer_results = [ScorerResult(**item) for item in data.get("scorers", [])]
        return result

    @property
    def passed(self) -> bool:
        if self.error:
            return False
        checks = [c for c in (self.judge_passed, self.reliability_passed) if c is not None]
        if self.score is not None:
            checks.append(self.score.passed)
        return bool(checks) and all(checks)


@dataclass
class SuiteResult:
    """Results of a suite run. The summary is derived from the per-case results."""

    results: List[CaseResult] = field(default_factory=list)
    manifest: Optional[Dict[str, Any]] = None
    id: str = field(default_factory=lambda: str(uuid4()))

    sampled: bool = False
    _metrics: Sequence[Metric] = field(default_factory=tuple, repr=False)

    @property
    def measurements(self) -> List[MetricResult]:
        return [_measure(metric, self.results, gate=not self.sampled) for metric in self._metrics]

    @property
    def spend(self) -> Dict[str, Dict[str, Any]]:
        """Known spending, with coverage so an unpriced call never looks free."""
        totals = {}
        for key in ("reader_cost", "followup_cost", "judge_cost", "total_cost"):
            if key == "followup_cost" and not any(key in row.usage for row in self.results):
                continue
            costs = [row.usage[key] for row in self.results if row.usage.get(key) is not None]
            totals[key] = {"subtotal": sum(costs) if costs else None, "count": len(costs), "total": self.total}
            role = key.removesuffix("_cost")
            coverage = RunMetrics()
            for row in self.results:
                observed = row.usage.get("cost_coverage", {}).get(role)
                if observed:
                    coverage._merge_cost(RunMetrics.from_dict(observed))
            if coverage.priced_calls or coverage.unpriced_calls:
                totals[key].update(
                    priced_calls=coverage.priced_calls,
                    unpriced_calls=coverage.unpriced_calls,
                    call_subtotal=coverage.cost,
                    cost_source=coverage.cost_source,
                )
        return totals

    @property
    def by_tag(self) -> Dict[str, List[MetricResult]]:
        groups: Dict[str, List[CaseResult]] = {}
        for row in self.results:
            for tag in row.tags:
                groups.setdefault(tag, []).append(row)
        return {tag: [_measure(metric, rows, gate=False) for metric in self._metrics] for tag, rows in groups.items()}

    @property
    def incomplete(self) -> int:
        return sum(not r.skipped and not r.timing.get("complete") for r in self.results)

    def compare(self, baseline: "SuiteResult") -> SuiteComparison:
        """Align two recorded results. No target or scorer runs during comparison."""
        if not isinstance(baseline, SuiteResult):
            raise ValueError("select two single suite runs")
        for suite in (self, baseline):
            if len({row.name for row in suite.results}) != len(suite.results):
                raise ValueError("comparison requires unique case names")
        return compare_runs(self.id, self.to_dict(), baseline.id, baseline.to_dict())

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    @property
    def metrics(self) -> Optional[RunMetrics]:
        """The cases' metrics summed, as a parallel step sums its steps'; None when no case has any."""
        case_metrics = [result.metrics for result in self.results if result.metrics is not None]
        if not case_metrics:
            return None
        total = RunMetrics()
        for metrics in case_metrics:
            total = total + metrics
        # The sum keeps the fastest case's time to first token, which says nothing for cases run one after
        # another, so it is dropped, as a workflow run's session metrics drop it.
        total.time_to_first_token = None
        # A failed or missing case can lack metrics altogether. Keep the known subtotal.
        if any(row.usage.get("total_cost") is None for row in self.results):
            total.cost = None
        return total

    @property
    def status(self) -> str:
        # An empty suite fails: CI gates compare == "PASS", and a typo'd tag must
        # not green-light a release having run nothing.
        if any(r.cancelled for r in self.results):
            return "CANCELLED"
        if not self.results:
            return "FAIL"
        if self.failed or any(m.passed is False for m in self.measurements):
            return "FAIL"
        if self.incomplete and any(isinstance(m, (FirstText, CompletionTime)) for m in self._metrics):
            return "FAIL"
        return "PASS"

    def to_dict(self) -> Dict[str, Any]:
        """Machine-readable payload. This shape is a contract parsed by CI consumers."""
        metrics = self.metrics
        return {
            "id": self.id,
            "sampled": self.sampled,
            "spend": self.spend,
            "measurements": [asdict(m) for m in self.measurements],
            "by_tag": {k: [asdict(m) for m in v] for k, v in self.by_tag.items()},
            "coverage": {
                "incomplete": self.incomplete,
                "skipped": sum(r.skipped for r in self.results),
                "errors": sum(bool(r.error) and not r.skipped for r in self.results),
            },
            **({"manifest": self.manifest} if self.manifest is not None else {}),
            "summary": {
                "total": self.total,
                "passed": self.passed,
                "failed": self.failed,
                "status": self.status,
                # Appended at the end of the summary: purely additive for CI consumers.
                "duration_seconds": round(sum((result.duration_seconds for result in self.results), 0.0), 3),
                "metrics": metrics.to_dict() if metrics is not None else None,
            },
            "cases": [
                {
                    "name": result.name,
                    "agent_id": result.agent_id,
                    "team_id": result.team_id,
                    "tags": list(result.tags),
                    "session_id": result.session_id,
                    "duration_seconds": result.duration_seconds,
                    "judge_passed": result.judge_passed,
                    "judge_reason": result.judge_reason,
                    "judge_score": result.judge_score,
                    "reliability_passed": result.reliability_passed,
                    "output": result.output,
                    "tools_called": list(result.tools_called),
                    **({"mocked_tools": list(result.mocked_tools)} if result.mocked_tools else {}),
                    "timed_out": result.timed_out,
                    "skipped": result.skipped,
                    "passed": result.passed,
                    "error": result.error,
                    # Appended at the end of the case payload (2.8.0): purely additive
                    # for CI consumers -- all three are null when no scorer is set.
                    "score_value": result.score.value if result.score is not None else None,
                    "score_passed": result.score.passed if result.score is not None else None,
                    "score_reason": result.score.reason if result.score is not None else None,
                    # The run's metrics with the judge's folded in; null when the run produced no output.
                    "metrics": result.metrics.to_dict() if result.metrics is not None else None,
                    # Appended at the end of the case payload: purely additive for CI consumers.
                    "run_id": result.run_id,
                    "question": result.question,
                    "retrieval": result.retrieval,
                    "timing": result.timing,
                    "usage": result.usage,
                    **({"model_id": result.model_id} if result.model_id else {}),
                    **({"trace_id": result.trace_id} if result.trace_id else {}),
                    **({"cancelled": True} if result.cancelled else {}),
                    **({"scorers": [asdict(item) for item in result.scorer_results]} if result.scorer_results else {}),
                }
                for result in self.results
            ],
        }


# Team and workflow runs yield their own error event classes (no shared base or
# is_error marker with the agent's) - match all three so the team/workflow
# fast-follows cannot silently reintroduce error loss. If run/base.py ever grows
# an is_error property (mirroring is_cancelled), switch to that.
_RUN_ERROR_EVENTS = (RunErrorEvent, TeamRunErrorEvent, WorkflowErrorEvent)

# Keyed by non-completed status; the "agent"/"team" label is prefixed at use.
_STATUS_ERRORS = {
    RunStatus.paused: "run paused awaiting user input",
    RunStatus.cancelled: "run cancelled",
    RunStatus.error: "run ended in error status",
}


def _copy_dependencies(dependencies: Dict[str, Any]) -> Dict[str, Any]:
    """Deep copy each value for one run; values deepcopy cannot handle keep the original reference."""
    copied = {}
    for key, value in dependencies.items():
        try:
            copied[key] = deepcopy(value)
        except Exception:
            copied[key] = value
    return copied


def _input_text(case: Case) -> str:
    # The judge takes text: a Message's text parts, joined, with media parts skipped. The
    # content is passed, not the Message, which get_text_from_message would dump as json.
    if isinstance(case.input, str):
        return case.input
    return get_text_from_message(case.input.content) if case.input.content is not None else ""


def _component_id(case: Case) -> str:
    # Fall back to the case name for targets without an id.
    if case.agent is not None:
        return case.agent.id or case.name
    if case.team is not None:
        return case.team.id or case.name
    return case.name


def _case_summary(case: Case, *, default_timeout: Optional[int]) -> Dict[str, Any]:
    """The case as listed, without running it: the --list payload and the suite route share it."""
    return {
        "name": case.name,
        "agent_id": _component_id(case) if case.agent is not None else None,
        "team_id": _component_id(case) if case.team is not None else None,
        "tags": list(case.tags),
        "timeout_seconds": case.timeout_seconds if case.timeout_seconds is not None else default_timeout,
    }


def _case_matches(case: Case, *, tag: Optional[str], name: Optional[str]) -> bool:
    if name is not None and case.name != name:
        return False
    if tag is not None and tag not in case.tags:
        return False
    return True


def _append_error(result: CaseResult, message: str) -> None:
    result.error = "; ".join(part for part in (result.error, message) if part)


def _tool_names(response: Union[RunOutput, TeamRunOutput]) -> Tuple[str, ...]:
    """Tool names fired during the run, in order. A team's members keep their calls in
    member_responses, so collect one level down - otherwise only the leader's
    delegate_task_to_member shows, not the member's real tool."""
    names = [tool.tool_name or "?" for tool in (response.tools or [])]
    for member in getattr(response, "member_responses", None) or []:
        names.extend(tool.tool_name or "?" for tool in (member.tools or []))
    return tuple(names)


def _extract_evidence(result: CaseResult, response: Union[RunOutput, TeamRunOutput]) -> None:
    """Copy the payload evidence fields (output, tools_called) off the run output."""
    try:
        result.output = response.get_content_as_string() if response.content is not None else ""
    except Exception:
        # get_content_as_string json-serializes non-str content and raises on
        # values json can't handle (datetime, bytes, ...) - fall back to repr
        # rather than failing the case on evidence extraction.
        result.output = str(response.content)
    result.tools_called = _tool_names(response)


async def _call_hook(hook: Callable[..., Any], *args: Any) -> Any:
    if iscoroutinefunction(hook):
        return await hook(*args)
    result = await asyncio.to_thread(hook, *args)
    if isawaitable(result):
        # Async callable objects and sync wrappers returning a coroutine land here:
        # iscoroutinefunction misses both, so await the result back on the loop
        # instead of silently dropping an un-awaited coroutine.
        return await result
    return result


def _call_presentation_hook(hook: Callable[..., Any], *args: Any) -> None:
    """Presentation hooks are sync-only: they run inline on the event loop.

    An async hook would return a coroutine that never executes - no rendering, no
    error, just a GC-time warning. Since setup/teardown DO await async callables,
    users will assume symmetry: surface the mistake as a hook error instead.
    """
    result = hook(*args)
    if iscoroutine(result):
        result.close()
        raise TypeError("presentation hooks must be sync callables; use setup/teardown for async work")


async def _run_case_body(
    case: Case,
    result: CaseResult,
    *,
    judge_model: Optional[Model],
    implicit_checks: Dict[str, ScorerResult],
    db: Optional[Union[BaseDb, AsyncBaseDb]],
    on_run_event: Optional[Callable[[Case, RunOutputEvent], None]],
) -> None:
    """Run the agent or team, then judge + reliability checks. Runs inside the case timeout; mutates result."""
    response: Optional[Union[RunOutput, TeamRunOutput]] = None
    component_errored = False
    # Pick the agent or team under test (exactly one is set) and label it for error messages.
    if case.agent is not None:
        runner: Union[Agent, Team] = case.agent
        component_label = "agent"
    else:
        runner = case.team  # type: ignore[assignment]
        component_label = "team"
    forward_events = on_run_event is not None
    mocks = (
        ToolMocks(dict(case.mock_tools), case.allow_unmocked_tools is not False)
        if case.mock_tools or case.allow_unmocked_tools is False
        else None
    )
    mock_token = active_mocks.set(mocks) if mocks is not None else None
    outage = None
    if case.mock_search is not None:
        outage = SearchOutage(case.mock_search[0] if isinstance(case.mock_search, tuple) else None)
    outage_token = active_outage.set(outage)
    scope = _observations.get()
    stream = _Stream(case.team is not None)
    try:
        async for event in runner.arun(
            input=case.input,
            stream=True,
            stream_events=True,
            yield_run_output=True,
            session_id=result.session_id,
            user_id=case.user_id,
            session_state=deepcopy(case.session_state),
            dependencies=_copy_dependencies(case.dependencies) if case.dependencies is not None else None,
            metadata=case.metadata,
            knowledge_filters=case.knowledge_filters,
        ):
            if isinstance(event, (RunOutput, TeamRunOutput)):
                # The final run output arrives in-stream (yield_run_output=True). It is
                # captured, not forwarded to on_run_event - on_case_end delivers it.
                # Response AND evidence fields are committed immediately: the stream can
                # stall after the final output (e.g. a hung persistence or user cleanup
                # call) and a timeout then must not discard what the run produced.
                response = event
                result.response = event
                result.run_id = event.run_id
                if case.agent is not None:
                    result.agent_id = resource_id(getattr(event, "agent_id", None)) or _component_id(case)
                else:
                    result.team_id = resource_id(getattr(event, "team_id", None)) or _component_id(case)
                result.model_id = resource_id(event.model)
                result.trace_id = resource_id(getattr(event, "trace_id", None)) or resource_id(
                    (event.metadata or {}).get("trace_id")
                )
                result.cancelled = event.status == RunStatus.cancelled
                result.metrics = RunMetrics.from_dict(event.metrics.to_dict()) if event.metrics is not None else None
                _extract_evidence(result, event)
                continue
            stream.record(event)
            if result.run_id is None and not isinstance(event, _RUN_ERROR_EVENTS):
                # Taken from the run's first event, so a case that errors or times out before its final
                # output still links to its run; a team's member error events carry the member's run id.
                result.run_id = getattr(event, "run_id", None)
            if isinstance(event, _RUN_ERROR_EVENTS):
                # The streaming path does not raise on in-run model/API failures: it
                # yields an error event and ends without the final RunOutput. Recorded
                # at capture time so a later timeout cannot discard it.
                component_errored = True
                # Agent/team error events carry the message in .content, the
                # workflow's in .error
                error_text = getattr(event, "content", None) or getattr(event, "error", None) or "unknown error"
                error_type = getattr(event, "error_type", None)
                if error_type:
                    error_text = f"{error_type}: {error_text}"
                _append_error(result, f"{component_label}: {error_text}")
            if forward_events and on_run_event is not None:
                try:
                    _call_presentation_hook(on_run_event, case, event)
                except Exception as exc:
                    # A presentation-hook bug must not read as a run failure: record
                    # it once and stop forwarding for the rest of this case.
                    forward_events = False
                    _append_error(result, f"hook: on_run_event {type(exc).__name__}: {exc}")
    except asyncio.CancelledError:
        # A tool can raise CancelledError while the task is not cancelled: record it on the case. A real
        # cancel (the case timeout, a shutdown) goes on; below Python 3.11 it cannot be told apart.
        cancelling = getattr(asyncio.current_task(), "cancelling", None)
        if cancelling is None or cancelling() > 0:
            raise
        _append_error(result, f"{component_label}: CancelledError")
        return
    except Exception as exc:
        # Only pre-stream failures (e.g. input validation) raise out of arun.
        _append_error(result, f"{component_label}: {type(exc).__name__}: {exc}")
        return

    finally:
        observed = scope.get(result.run_id or stream.run_id or "") if scope else None
        stream.finish(result, observed, case.retrieval)
        if outage is not None:
            # Copied contexts in background tasks can outlive a cancelled run.
            outage.active = False
        active_outage.reset(outage_token)
        if mock_token is not None and mocks is not None:
            active_mocks.reset(mock_token)
            result.mocked_tools = tuple(mocks.calls)
            for error in dict.fromkeys(mocks.errors):
                if error not in (result.error or ""):
                    _append_error(result, error)
    if mocks is not None and mocks.errors:
        return

    # Only a completed run is gradeable: paused/cancelled runs carry placeholder
    # content (e.g. HITL boilerplate), and any other status (pending, running,
    # regenerated, ...) is not a real answer either.
    gradeable = not component_errored and response is not None and response.status == RunStatus.completed
    if not gradeable:
        if not component_errored:
            if response is None:
                _append_error(result, f"{component_label}: no run output recorded")
            else:
                _append_error(
                    result,
                    # `or` instead of a .get() default: the default is evaluated eagerly,
                    # and a duck-typed agent or team may yield status=None (no .value).
                    f"{component_label}: "
                    + (
                        _STATUS_ERRORS.get(response.status)
                        or f"run ended with status {getattr(response.status, 'value', response.status)}"
                    ),
                )
        return

    checks = tuple(case._checks)
    if case.expected_tool_calls:
        check = implicit_checks["reliability"]
        check.status = "ERROR"  # A timeout in the check must not look like a skip.
        # A team's real tool calls live in nested member runs; ReliabilityEval merges those via
        # team_response= (agent_response= sees only the top-level messages - a team leader's
        # delegation).
        try:
            reliability = await ReliabilityEval(
                name=case.name,
                agent_response=response if isinstance(response, RunOutput) else None,
                team_response=response if isinstance(response, TeamRunOutput) else None,
                expected_tool_calls=list(case.expected_tool_calls),
                allow_additional_tool_calls=case.allow_additional_tool_calls,
                db=db,
                show_spinner=False,
                telemetry=False,
            ).arun()
        except Exception as exc:
            _append_error(result, f"reliability: {type(exc).__name__}: {exc}")
        else:
            if reliability is None:
                _append_error(result, "reliability: returned no result")
            else:
                result.reliability_passed = check.passed = reliability.eval_status == "PASSED"
                check.status = "PASS" if check.passed else "FAIL"
                check.value = float(check.passed)
                if not check.passed:
                    check.reason = f"expected {list(case.expected_tool_calls)}, called {list(result.tools_called)}"

    if response is not None:
        from agno.scorer.citations import _inspections

        inspection_token = _inspections.set({})
        try:
            await _score_checks(case, result, response, checks)
        finally:
            _inspections.reset(inspection_token)
        if case._implicit_judge and (
            not case.short_circuit
            or (
                not result.error
                and result.reliability_passed is not False
                and (result.score is None or result.score.passed)
            )
        ):
            check = implicit_checks["criteria"]
            check.status = "ERROR"
            await _judge(case, result, judge_model, db)
            if result.judge_passed is not None:
                check.passed = result.judge_passed
                check.status = "PASS" if check.passed else "FAIL"
                check.reason = result.judge_reason
                check.value = (result.judge_score - 1) / 9 if result.judge_score is not None else float(check.passed)
                if result.judge_score is not None:
                    check.detail = {"raw_score": result.judge_score}


def _record_judge(result: CaseResult, metrics: Optional[RunMetrics], *, legacy: bool = False) -> None:
    if metrics is None or (
        metrics.cost is None and not metrics.unpriced_calls and not metrics.total_tokens and not metrics.priced_calls
    ):
        metrics = RunMetrics(unpriced_calls=1)
    _judge_usage(result.usage, metrics)
    result.metrics = result.metrics or RunMetrics()
    if legacy:
        # AgentAsJudgeEval already prefixed its model details.
        result.metrics += metrics
    else:
        accumulate_eval_metrics(metrics, result.metrics, prefix="judge")


async def _judge(
    case: Case, result: CaseResult, judge_model: Optional[Model], db: Optional[Union[BaseDb, AsyncBaseDb]]
) -> None:
    if case.criteria:
        input_text = _input_text(case)
        if not input_text:
            # The judge takes text only, so a Message with no text leaves it grading the reply
            # against an empty question. Passing the media to the judge is not supported yet.
            log_debug(f"Judging without a question, the input has no text: {case.name}")
        judge_metrics = RunMetrics()
        try:
            judge = await AgentAsJudgeEval(
                name=case.name,
                criteria=case.criteria,
                # Numeric mode grades 1-10 and derives passed = score >= threshold itself, so the
                # verdict still gates cleanly; binary mode ignores threshold.
                # cast the str-enum to the Literal scoring_strategy declares; the value is unchanged.
                scoring_strategy=cast(Literal["binary", "numeric"], case.judge_mode),
                threshold=case.judge_threshold,
                model=judge_model,
                db=db,
                show_spinner=False,
                # Preserve EvalSuite's existing policy: its internally-created evals
                # do not emit hidden telemetry, and the suite has no telemetry option.
                telemetry=False,
            ).arun(
                input=input_text,
                output=result.output or "",
                run_metrics=judge_metrics,
            )
        except Exception as exc:
            _append_error(result, f"judge: {type(exc).__name__}: {exc}")
        else:
            if judge is not None and judge.results:
                result.judge_passed = judge.results[0].passed
                result.judge_reason = judge.results[0].reason or None
                # None in binary mode; the 1-10 number in numeric mode, kept so a payload can
                # track quality drift a bare pass/fail would hide.
                result.judge_score = getattr(judge.results[0], "score", None)
            else:
                _append_error(result, "judge: returned no result")
        finally:
            _record_judge(result, judge_metrics, legacy=True)


async def _score_checks(
    case: Case, result: CaseResult, response: Union[RunOutput, TeamRunOutput], checks: Tuple[Scorer, ...]
) -> None:
    if case.short_circuit:
        checks = tuple(sorted(checks, key=lambda check: isinstance(check, JudgeScorer)))
    result.scorer_results = [ScorerResult(_scorer_name(check)) for check in checks]
    failed = result.reliability_passed is False or bool(result.error)
    scores = []
    for check, item in zip(checks, result.scorer_results):
        if case.short_circuit and failed:
            item.reason = "previous check failed"
            continue
        start = time.perf_counter()
        call = None
        try:
            if isinstance(check, JudgeScorer):
                item.model_id = resource_id(check.model)
                call = _JudgeCall(check, case)
                score, metrics = await check._ascore_case(response, case.expected, case, call=call)
                call = None
                if (score.detail or {}).get("stage") != "evidence":
                    _record_judge(result, metrics)
                if check.use_case_criteria:
                    result.judge_passed = score.passed
                    result.judge_reason = score.reason
                    result.judge_score = (score.detail or {}).get("raw_score")
            else:
                score = await check.ascore(response, case.expected)
            item.detail = to_json_types(score.detail) if score.detail is not None else None
            item.value, item.passed, item.reason = score.value, score.passed, score.reason
            item.status = "PASS" if score.passed else "FAIL"
            failed = failed or not score.passed
            scores.append(score)
        except asyncio.CancelledError:
            item.status = "ERROR"
            if call is not None:
                _record_judge(result, call.metrics)
            item.reason = "scoring cancelled"
            raise
        except Exception as exc:
            failed = True
            item.status = "ERROR"
            if call is not None and not isinstance(exc, _EvidenceError):
                _record_judge(result, call.metrics)
            item.detail = (
                {"stage": "evidence", "error": type(exc.__cause__).__name__}
                if isinstance(exc, _EvidenceError)
                else None
            )
            item.reason = f"{type(exc).__name__}: {exc}"
            _append_error(result, f"scorer {item.name}: {item.reason}")
        finally:
            item.duration_seconds = time.perf_counter() - start
    if len(checks) == 1 and scores:
        result.score = scores[0]
    elif scores:
        result.score = Score(
            min((score.value for score in scores), default=0) if len(scores) == len(checks) else 0,
            len(scores) == len(checks) and all(score.passed for score in scores),
            "; ".join(f"{r.name}: {r.reason or r.status}" for r in result.scorer_results),
        )


def _new_session_id(case: Case) -> str:
    # Fit a 128-character column and keep the id usable in the session route.
    return f"eval-{case.name[:100].replace('/', '-')}-{uuid4().hex[:8]}"


def _accepts_session_id(hook: Callable[..., Any], *, repeated: bool) -> bool:
    try:
        parameter = signature(hook).parameters.get("session_id")
    except (TypeError, ValueError):
        return False
    return (
        parameter is not None
        and (repeated or parameter.default is parameter.empty)
        and parameter.kind in (parameter.POSITIONAL_OR_KEYWORD, parameter.KEYWORD_ONLY)
    )


def _session_setup(hook: Callable[..., Any], session_id: str, *, repeated: bool = False) -> Callable[..., Any]:
    """Keep single-run hook defaults, but override pinned defaults when a round remaps the session."""
    if _accepts_session_id(hook, repeated=repeated):
        return partial(hook, session_id=session_id)
    return hook


async def _arun_case(
    case: Case,
    *,
    default_timeout: int,
    judge_model: Optional[Model],
    db: Optional[Union[BaseDb, AsyncBaseDb]],
    on_run_event: Optional[Callable[[Case, RunOutputEvent], None]],
) -> CaseResult:
    start = time.perf_counter()
    result = CaseResult(
        name=case.name,
        tags=tuple(case.tags),
        agent_id=_component_id(case) if case.agent is not None else None,
        team_id=_component_id(case) if case.team is not None else None,
        question=_input_text(case),
        session_id=case.session_id or _new_session_id(case),
    )
    timeout = case.timeout_seconds if case.timeout_seconds is not None else default_timeout
    judge_model = cast(Optional[Model], case.judge_model or judge_model)
    implicit_checks: Dict[str, ScorerResult] = {}
    if case._implicit_judge:
        implicit_checks["criteria"] = ScorerResult(
            "criteria", model_id=resource_id(judge_model) or _DEFAULT_JUDGE_MODEL_ID
        )
    if case.expected_tool_calls:
        implicit_checks["reliability"] = ScorerResult("reliability")

    context: Any = None
    setup_completed = True
    if case.setup is not None:
        try:
            context = await _call_hook(_session_setup(case.setup, result.session_id))
        except Exception as exc:
            _append_error(result, f"setup: {type(exc).__name__}: {exc}")
            setup_completed = False

    if setup_completed:
        scope: Dict[str, _PageObservation] = {}
        token = _observations.set(scope)
        try:
            try:
                await asyncio.wait_for(
                    _run_case_body(
                        case,
                        result,
                        judge_model=judge_model,
                        implicit_checks=implicit_checks,
                        db=db,
                        on_run_event=on_run_event,
                    ),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                result.timed_out = True
                _append_error(result, f"timeout: exceeded {timeout}s")
        finally:
            _observations.reset(token)
            scope.clear()
            # Teardown runs even on timeout/error - a mutation may have landed before
            # the clock ran out. A teardown failure must be visible in the payload,
            # not only on a console.
            if case.teardown is not None:
                try:
                    await _call_hook(case.teardown, context, result)
                except Exception as exc:
                    _append_error(result, f"cleanup: {type(exc).__name__}: {exc}")

    # Include implicit and skipped checks in the same named evidence as explicit scorers.
    if not result.scorer_results:
        result.scorer_results = [ScorerResult(_scorer_name(s), reason="run did not complete") for s in case._checks]
    result.scorer_results.extend(implicit_checks.values())
    for item in result.scorer_results:
        if item.status in ("ERROR", "SKIPPED") and not item.reason:
            item.reason = result.error or "previous check failed"
    result.duration_seconds = round(time.perf_counter() - start, 3)
    return result


@overload
async def arun_cases(
    cases: Union[EvalSuite, Sequence[Case]], *, repeat: Literal[1] = 1, **kwargs: "Unpack[_CaseOptions]"
) -> SuiteResult: ...


@overload
async def arun_cases(
    cases: Union[EvalSuite, Sequence[Case]], *, repeat: int, **kwargs: "Unpack[_CaseOptions]"
) -> "Union[SuiteResult, RepeatedResult]": ...


async def arun_cases(
    cases: Union[EvalSuite, Sequence[Case]],
    *,
    tag: Optional[str] = None,
    name: Optional[str] = None,
    default_timeout: int = 120,
    judge_model: Optional[Model] = None,
    db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
    on_case_start: Optional[Callable[[Case], None]] = None,
    on_case_end: Optional[Callable[[Case, CaseResult], None]] = None,
    on_run_event: Optional[Callable[[Case, RunOutputEvent], None]] = None,
    repeat: int = 1,
) -> "Union[SuiteResult, RepeatedResult]":
    """Run the selected cases sequentially and retain every repetition.

    Args:
        cases: The cases to select from, or an EvalSuite.
        repeat: Return a RepeatedResult when greater than one. Requires unique case names.
        tag: Keep only cases with this tag.
        name: Keep only the case with this name.
        default_timeout: Per-case timeout in seconds, when Case.timeout_seconds is None.
        judge_model: Suite-wide default judge model; Case.judge_model overrides it.
        db: Passed to AgentAsJudgeEval/ReliabilityEval so results log to storage.
        on_case_start: Presentation hook, called before each case runs.
        on_case_end: Presentation hook, called with each case and its CaseResult -
            including the skipped cases appended after an abort (result.skipped=True),
            so hook-driven reporters and to_dict() agree on the case count.
        on_run_event: Presentation hook, called with every streamed run event.

    Performs no console I/O - all presentation flows through the hooks. Hooks are
    plain sync callables invoked on the event loop; keep them fast. A hook that
    raises (or an async hook, which is rejected) is recorded on the case
    ("hook: ..." error) without aborting the suite.

    A cancelled run aborts the suite: the unrun cases are recorded as failed with a
    "skipped: ..." error so the payload still accounts for every selected case. This
    fires on a cancelled RunOutput - a server-side cancel_run, or a KeyboardInterrupt
    agno converts into one.
    """
    if _positive(repeat, "repeat") > 1:
        from agno.eval.repeat import RepeatedResult
        from agno.eval.runner import arun_evals

        suite = cases if isinstance(cases, EvalSuite) else EvalSuite("cases", cases)
        group = await arun_evals(
            [suite],
            repeat=repeat,
            tag=tag,
            name=name,
            default_timeout=default_timeout,
            judge_model=judge_model,
            db=db,
            on_case_start=on_case_start,
            on_case_end=on_case_end,
            on_run_event=on_run_event,
        )
        report = group.results[suite.id]
        assert isinstance(report, RepeatedResult)
        return report
    pool = cases.cases if isinstance(cases, EvalSuite) else tuple(cases)
    selected = (
        cases._resolve(tag=tag, name=name)
        if isinstance(cases, EvalSuite)
        else tuple(c for c in pool if _case_matches(c, tag=tag, name=name))
    )
    return await _arun_selected(
        selected,
        suite=cases if isinstance(cases, EvalSuite) else None,
        sampled=len(selected) < len(pool),
        default_timeout=default_timeout,
        judge_model=judge_model,
        db=db,
        on_case_start=on_case_start,
        on_case_end=on_case_end,
        on_run_event=on_run_event,
    )


async def _arun_selected(
    selected: Sequence[Case],
    *,
    suite: Optional[EvalSuite] = None,
    sampled: bool = False,
    results: Optional[List[CaseResult]] = None,
    checkpoint: Optional[Callable[[], Awaitable[None]]] = None,
    default_timeout: int = 120,
    judge_model: Optional[Model] = None,
    db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
    on_case_start: Optional[Callable[[Case], None]] = None,
    on_case_end: Optional[Callable[[Case, CaseResult], None]] = None,
    on_run_event: Optional[Callable[[Case, RunOutputEvent], None]] = None,
) -> SuiteResult:
    """One execution loop for resolved cases. Only AgentOS supplies an awaited checkpoint."""
    if isinstance(judge_model, str):
        judge_model = get_model(judge_model)
    for case in selected:
        case._validate_ready()
    manifest = suite_manifest(suite, selected) if suite else None

    if results is None:
        results = []
    cancelled = False
    for case in selected:
        if cancelled:
            result = CaseResult._skipped(case, "CANCELLED")
        else:
            start_hook_error: Optional[str] = None
            if on_case_start is not None:
                try:
                    _call_presentation_hook(on_case_start, case)
                except Exception as exc:
                    start_hook_error = f"hook: on_case_start {type(exc).__name__}: {exc}"
            result = await _arun_case(
                case,
                default_timeout=default_timeout,
                judge_model=judge_model,
                db=db,
                on_run_event=on_run_event,
            )
            if start_hook_error:
                _append_error(result, start_hook_error)
            cancelled = result.cancelled
        results.append(result)
        if on_case_end is not None:
            try:
                _call_presentation_hook(on_case_end, case, result)
            except Exception as exc:
                _append_error(result, f"hook: on_case_end {type(exc).__name__}: {exc}")
        if checkpoint is not None and not result.skipped:
            await checkpoint()

    # Some toolkit transports schedule async close work after a case finishes.
    # Yielding once before the loop closes avoids "event loop is closed" noise.
    await asyncio.sleep(0)
    return SuiteResult(results=results, manifest=manifest, sampled=sampled, _metrics=suite.metrics if suite else ())


@overload
def run_cases(
    cases: Union[EvalSuite, Sequence[Case]], *, repeat: Literal[1] = 1, **kwargs: "Unpack[_CaseOptions]"
) -> SuiteResult: ...


@overload
def run_cases(
    cases: Union[EvalSuite, Sequence[Case]], *, repeat: int, **kwargs: "Unpack[_CaseOptions]"
) -> "Union[SuiteResult, RepeatedResult]": ...


def run_cases(
    cases: Union[EvalSuite, Sequence[Case]],
    *,
    tag: Optional[str] = None,
    name: Optional[str] = None,
    default_timeout: int = 120,
    judge_model: Optional[Model] = None,
    db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
    on_case_start: Optional[Callable[[Case], None]] = None,
    on_case_end: Optional[Callable[[Case, CaseResult], None]] = None,
    on_run_event: Optional[Callable[[Case, RunOutputEvent], None]] = None,
    repeat: int = 1,
) -> "Union[SuiteResult, RepeatedResult]":
    """Sync wrapper over arun_cases. The whole suite runs on a single event loop."""
    return asyncio.run(
        arun_cases(
            cases,
            repeat=repeat,
            tag=tag,
            name=name,
            default_timeout=default_timeout,
            judge_model=judge_model,
            db=db,
            on_case_start=on_case_start,
            on_case_end=on_case_end,
            on_run_event=on_run_event,
        )
    )


class _CliRenderer:
    """Console UI for cli(), driven entirely by the public runner hooks.

    All model- and user-derived strings (case names, outputs, tool names, judge
    reasons, errors) are markup-escaped: a model emitting rich tags like [/dim]
    must not crash or restyle the console.
    """

    def __init__(self, console: "Console", total: int, verbose: bool) -> None:
        self._console = console
        self._total = total
        self._verbose = verbose
        self._status: Optional["Status"] = None
        self._base_label = ""

    def on_case_start(self, case: Case) -> None:
        from rich.markup import escape
        from rich.status import Status

        self._base_label = f"[bold]running[/bold] {escape(_component_id(case))}…"
        self._status = Status(self._base_label, console=self._console, spinner="dots")
        self._status.start()

    def on_run_event(self, case: Case, event: RunOutputEvent) -> None:
        from rich.markup import escape

        if self._status is None:
            return
        event_type = getattr(event, "event", None)
        if event_type == "ToolCallStarted":
            tool = getattr(event, "tool", None)
            tool_name = getattr(tool, "tool_name", None)
            if tool_name:
                self._status.update(
                    f"[bold]running[/bold] {escape(_component_id(case))} → [cyan]{escape(tool_name)}[/cyan]…"
                )
        elif event_type == "ToolCallCompleted":
            self._status.update(self._base_label)

    def close(self) -> None:
        """Stop the active spinner, restoring the terminal. Safe to call repeatedly."""
        if self._status is not None:
            self._status.stop()
            self._status = None

    def on_case_end(self, case: Case, result: CaseResult) -> None:
        from rich.markup import escape

        from agno.eval._terminal import _detail

        self.close()
        # Group runs also report search cases here, and a single case is rendered in full by the final report.
        if not isinstance(result, CaseResult) or self._total == 1:
            return
        if result.skipped:
            # Skipped cases never started, so there is no rule header or response
            # to render - one compact line each keeps the abort visible.
            self._console.print(f"[dim]skipped:[/dim] {escape(result.name)}")
            return
        if self._verbose:
            _detail(self._console, result, verbose=True)
            return
        self._console.rule(f"[bold]{escape(case.name)}[/bold]")
        self._print_response(result)
        self._print_verdicts(case, result)

    def _print_response(self, result: CaseResult) -> None:
        from rich.markup import escape

        self._console.print()
        self._console.print("[bold]Response[/bold]")
        if result.output:
            self._console.print(result.output, markup=False)
        else:
            self._console.print("[dim](empty)[/dim]")
        if result.tools_called:
            names = ", ".join(result.tools_called)
            self._console.print(f"\n[dim]tools fired:[/dim] {escape(names)}")

    def _print_verdicts(self, case: Case, result: CaseResult) -> None:
        from rich.markup import escape

        if result.judge_passed is not None:
            style = "green" if result.judge_passed else "red"
            verdict = "PASS" if result.judge_passed else "FAIL"
            self._console.print(f"\n[bold]Judge:[/bold] [{style}]{verdict}[/{style}]")
            if result.judge_reason:
                self._console.print(f"[dim]  {escape(result.judge_reason)}[/dim]")
        if result.reliability_passed is not None:
            style = "green" if result.reliability_passed else "red"
            verdict = "PASS" if result.reliability_passed else "FAIL"
            line = f"\n[bold]Reliability:[/bold] [{style}]{verdict}[/{style}]"
            if case.expected_tool_calls:
                expected = ", ".join(case.expected_tool_calls)
                line += f"  [dim]expected: {escape(expected)}[/dim]"
            self._console.print(line)
        if result.error:
            self._console.print(f"\n[red]error:[/red] {escape(result.error)}")


def _write_json_output(console: "Console", path: Path, payload: Dict[str, Any]) -> bool:
    """Write the JSON payload and echo the path; returns False on a write failure.

    A bad --json-output path must be a clean error line and a failing exit code,
    not a traceback through cli().
    """
    from rich.markup import escape

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, default=json_serializer) + "\n", encoding="utf-8")
    except OSError as exc:
        console.print(f"[red]error:[/red] cannot write json output to {escape(str(path))}: {escape(str(exc))}")
        return False
    console.print(f"[dim]json output:[/dim] {escape(str(path))}")
    return True


async def acli(
    cases: Union[EvalSuite, Sequence[Case], "SearchEval", Sequence[Union[EvalSuite, "SearchEval"]]],
    *,
    db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
    judge_model: Optional[Model] = None,
    default_timeout: int = 120,
    default_suites: Optional[Sequence[str]] = None,
    argv: Optional[Sequence[str]] = None,
    mcp_tools: Optional[Sequence[Any]] = None,
    metadata: Optional[Metadata] = None,
    setup: Optional[Callable[[], Any]] = None,
) -> int:
    """Async variant of cli() for callers already inside an event loop.

    mcp_tools: MCP toolkits (e.g. the case components' registry tools) to
    connect in this loop before the cases run and close again afterwards --
    what the AgentOS lifespan does for a server, for an eval process. Connect
    failures are logged per tool and the cases still run; a tool that never
    connected is not closed.
    """
    import argparse

    from rich.console import Console
    from rich.markup import escape

    from agno.eval._terminal import _case_list, _catalog, _comparison, _report
    from agno.eval.runner import Evaluation, _select, arun_evals
    from agno.eval.search import SearchEval

    if not isinstance(cases, (EvalSuite, SearchEval)):
        # The cases are read more than once, which would exhaust a generator.
        cases = tuple(cases)  # type: ignore[assignment]
    group: List[Evaluation] = []
    if isinstance(cases, SearchEval):
        group = [cases]
    elif not isinstance(cases, EvalSuite) and any(not isinstance(c, Case) for c in cases):
        group = list(cast(Sequence[Evaluation], cases))
    parser = argparse.ArgumentParser(description="Run the eval suite, or a subset with --name/--tag.")
    parser.add_argument("--repeat", type=int, default=1, help="Run the same selection this many times")
    if group or isinstance(cases, EvalSuite):
        parser.add_argument("--suite")
    if group:
        parser.add_argument("--limit", type=int)
        parser.add_argument("--workers", type=int)
    parser.add_argument(
        "--compare", nargs=2, type=Path, metavar=("BASELINE", "CANDIDATE"), help="Compare saved reports offline"
    )
    parser.add_argument("--name", default=None, help="Run only the case with this name")
    parser.add_argument("--tag", default=None, help="Run only cases with this tag")
    parser.add_argument("--timeout", type=int, default=default_timeout, help="Default per-case timeout in seconds")
    parser.add_argument("--json-output", type=Path, default=None, help="Write machine-readable JSON results")
    parser.add_argument(
        "--list",
        action="store_true",
        dest="list_cases",
        help="List evaluations, or show questions in a selected suite, without running them",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Render the full run panels (Message, Tool Calls, Response) after each case",
    )
    try:
        args = parser.parse_args(argv if argv is None else list(argv))
    except SystemExit as exc:
        # argparse exits on --help and usage errors; return the code instead of
        # letting SystemExit tear through a host event loop (server, notebook).
        return exc.code if isinstance(exc.code, int) else 2

    console = Console()
    if args.repeat < 1:
        console.print("--repeat must be a positive integer", style="red")
        return 2
    if args.compare:
        try:
            if args.name or args.tag or args.list_cases or getattr(args, "limit", None):
                raise ValueError("compare takes two saved reports and an optional suite")
            before, after = (json.loads(path.read_text()) for path in args.compare)
            from agno.eval.comparison import compare_saved

            comparison = compare_saved(after, before, suite_id=getattr(args, "suite", None))
            _comparison(console, comparison, args.verbose)
            if args.json_output and not _write_json_output(console, args.json_output, comparison.model_dump()):
                return 2
            return 0
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            console.print(str(exc), markup=False, style="red")
            return 2
    if not group and ((args.repeat > 1 and not args.list_cases) or getattr(args, "suite", None)):
        try:
            group = [cases if isinstance(cases, EvalSuite) else EvalSuite("cases", cast(Sequence[Case], cases))]
        except ValueError as exc:
            console.print(str(exc), markup=False, style="red")
            return 2
        args.limit = args.workers = None
        args.suite = getattr(args, "suite", None)
    selected: List[Case] = []
    registered = cases if isinstance(cases, EvalSuite) else None
    if group:
        try:
            if default_suites is not None:
                if (
                    isinstance(default_suites, str)
                    or not default_suites
                    or not set(default_suites).issubset({ev.id for ev in group})
                ):
                    raise ValueError("default_suites must identify available evaluations")
                if args.suite is None and not args.list_cases:
                    group = [ev for ev in group if ev.id in default_suites]
            available = list(group)
            group = _select(
                group,
                args.suite,
                args.name,
                args.tag,
                args.limit,
                args.workers,
                listing=args.list_cases,
            )
        except (TypeError, ValueError) as exc:
            console.print(escape(str(exc)))
            return 2
        if not args.list_cases and args.suite is None:
            matched_ids = {ev.id for ev in group}
            for ev in available:
                if ev.id not in matched_ids:
                    console.print(f"Skipped {ev.id} (no matching cases)", style="dim", markup=False)
        if args.list_cases:
            selections: Dict[str, Sequence[Union[Case, SearchCase]]] = {
                ev.id: ev.select(name=args.name, tag=args.tag, limit=args.limit)
                if isinstance(ev, SearchEval)
                else ev._resolve(name=args.name, tag=args.tag)
                for ev in group
            }
            if args.suite is None and len(available) > 1:
                _catalog(console, selections, default_suites or list(selections))
            else:
                for suite_id, rows in selections.items():
                    _case_list(console, suite_id, rows, default_timeout=args.timeout)
            if args.json_output:
                listing = {
                    suite_id: [
                        {"query": row.query, "name": row.name, "tags": list(row.tags)}
                        if isinstance(row, SearchCase)
                        else _case_summary(row, default_timeout=args.timeout)
                        for row in rows
                    ]
                    for suite_id, rows in selections.items()
                }
                if not _write_json_output(console, args.json_output, {"evaluations": listing}):
                    return 2
            return 0
    else:
        if isinstance(cases, EvalSuite):
            try:
                selected = list(cases._resolve(tag=args.tag, name=args.name))
            except (TypeError, ValueError) as exc:
                console.print(escape(str(exc)))
                return 2
            cases = cases.cases
        else:
            cases = cast(Sequence[Case], cases)
            selected = [case for case in cases if _case_matches(case, tag=args.tag, name=args.name)]
        if not selected:
            console.print(f"[red]no cases selected[/red] {escape(f'(name={args.name!r}, tag={args.tag!r})')}")
            console.print(f"  [dim]available:[/dim] {escape(', '.join(case.name for case in cases))}")
            return 2

        if args.list_cases:
            _case_list(console, registered.id if registered else "Evaluations", selected, default_timeout=args.timeout)
            if args.json_output is not None:
                payload = {"cases": [_case_summary(case, default_timeout=args.timeout) for case in selected]}
                if not _write_json_output(console, args.json_output, payload):
                    return 1
            return 0

        # Reject incomplete standalone cases before connecting any tools.
        try:
            for case in selected:
                case._validate_ready()
        except (TypeError, ValueError) as exc:
            console.print(escape(str(exc)))
            return 2

    if setup is not None and args.repeat == 1:
        try:
            await _call_hook(setup)
        except Exception as exc:
            console.print(escape(f"setup: {type(exc).__name__}"))
            return 2

    resolved_metadata: Dict[str, Any] = {}
    if not group and args.json_output is not None:
        try:
            resolved_metadata = await resolve_metadata(metadata)
        except Exception as exc:
            console.print(escape(f"metadata: {type(exc).__name__}"))
            return 2

    # Connected here, after the --list and no-match early returns, so only an
    # actual run pays for (and has to tear down) live MCP sessions.
    connected_mcp_tools: List[Any] = []

    def _genuinely_cancelled() -> bool:
        # Detectable on Python 3.11+; below that a genuine cancel during this
        # bookkeeping is absorbed like a connect failure.
        cancelling = getattr(asyncio.current_task(), "cancelling", None)
        return cancelling is not None and cancelling() > 0

    async def _drop_partial_mcp_state(tool: Any) -> None:
        # A failed connect can leave partially-entered transport contexts that
        # poison a later reconnect; connect()'s own cleanup does not always
        # run (a CancelledError bypasses it, and initialize() failures return
        # with the dead session still attached).
        safe_cleanup = getattr(tool, "_safe_cleanup", None)
        if safe_cleanup is None:
            return
        try:
            maybe = safe_cleanup()
            if isawaitable(maybe):
                await maybe
        except BaseException:
            pass

    async def _close_connected_mcp_tools() -> None:
        cancelled: Optional[BaseException] = None
        for tool in connected_mcp_tools:
            try:
                await tool.close()
            except asyncio.CancelledError as exc:
                # Keep releasing the remaining tools, then let the host's
                # cancel land instead of reporting a normal exit.
                if _genuinely_cancelled():
                    cancelled = exc
            except BaseException:
                pass
            if cancelled is None and _genuinely_cancelled():
                # The real MCPTools.close() swallows everything it is handed,
                # a delivered cancel included -- the task-level counter is the
                # only trace left of it.
                cancelled = asyncio.CancelledError()
        if cancelled is not None:
            raise cancelled

    try:
        for tool in mcp_tools or []:
            if getattr(tool, "initialized", False):
                # Connected by someone else (a server lifespan, the caller
                # itself); not ours to manage -- connect() would no-op and
                # closing it afterwards would tear down a session we never
                # opened.
                continue
            try:
                await tool.connect()
            except BaseException as exc:
                # BaseException: the mcp client surfaces an unreachable server
                # as CancelledError out of its cancel scopes, bypassing
                # connect()'s own fail-soft handler. Unlike a private loop,
                # this coroutine runs on the caller's loop where cancellation
                # can also be genuine -- re-raise that so the host's cancel
                # still lands.
                if isinstance(exc, asyncio.CancelledError) and _genuinely_cancelled():
                    await _drop_partial_mcp_state(tool)
                    raise
                await _drop_partial_mcp_state(tool)
                console.print(f"[yellow]warning:[/yellow] failed to connect MCP tool: {escape(repr(exc))}")
            else:
                if getattr(tool, "initialized", True):
                    connected_mcp_tools.append(tool)
                else:
                    # connect() is fail-soft and can return without a usable
                    # session (initialize() failures leave the toolkit
                    # uninitialized); close() would no-op on it, so it is not
                    # connected for our purposes.
                    await _drop_partial_mcp_state(tool)
                    tool_name = getattr(tool, "name", type(tool).__name__)
                    console.print(
                        f"[yellow]warning:[/yellow] failed to connect MCP tool: "
                        f"{escape(str(tool_name))} did not yield a usable session"
                    )
    except BaseException:
        await _close_connected_mcp_tools()
        raise

    if group:
        from agno.eval.repeat import _conversation

        total = sum(len(ev.select(tag=args.tag, name=args.name)) for ev in group if isinstance(ev, EvalSuite))
        round_total = total
        unseeded = []
        if args.repeat > 1:
            for ev in group:
                if isinstance(ev, SearchEval):
                    round_total += len(ev.select(tag=args.tag, name=args.name, limit=args.limit))
                    continue
                seen = set()
                for case in ev._resolve(tag=args.tag, name=args.name):
                    key = _conversation(case)
                    if not case.session_id or key in seen:
                        continue
                    seen.add(key)
                    if case.setup is None or not _accepts_session_id(case.setup, repeated=True):
                        unseeded.append(case.name)

        round_number = completed = 0

        async def start_round() -> None:
            nonlocal round_number, completed
            round_number += 1
            completed = 0
            if round_number == 1 and unseeded:
                console.print(
                    f"Using fresh sessions for {', '.join(unseeded)}. Stored history is not loaded. "
                    "Seed each conversation with a case setup(session_id) hook.",
                    markup=False,
                    style="yellow",
                )
            console.print(f"Round {round_number}/{args.repeat}", style="bold")
            if setup is not None:
                await _call_hook(setup)

        def show_progress(case: Union[Case, SearchCase], result: Any) -> None:
            nonlocal completed
            completed += 1
            name = case.name if isinstance(case, Case) else case.name or case.query
            console.print(f"  {completed}/{round_total}  {name}", markup=False, style="dim")

        renderer = _CliRenderer(console=console, total=total, verbose=args.verbose)
        try:
            aggregate = await arun_evals(
                group,
                tag=args.tag,
                name=args.name,
                workers=args.workers,
                limit=args.limit,
                default_timeout=args.timeout,
                db=db,
                judge_model=judge_model,
                metadata=metadata,
                on_case_end=renderer.on_case_end if args.repeat == 1 else show_progress,
                repeat=args.repeat,
                setup=start_round if args.repeat > 1 else None,
            )
            for report in aggregate.results.values():
                _report(console, report, verbose=args.verbose and not (total > 1 and isinstance(report, SuiteResult)))
            if args.json_output and not _write_json_output(console, args.json_output, aggregate.to_dict()):
                return 2
            return aggregate.exit_code
        except Exception as exc:
            console.print(escape(f"{type(exc).__name__}: {exc}"))
            return 2
        finally:
            await _close_connected_mcp_tools()

    renderer = _CliRenderer(console=console, total=len(selected), verbose=args.verbose)
    try:
        suite = await _arun_selected(
            selected,
            suite=registered,
            sampled=len(selected) < len(registered.cases if registered else cast(Sequence[Case], cases)),
            default_timeout=args.timeout,
            judge_model=judge_model,
            db=db,
            on_case_start=renderer.on_case_start,
            on_case_end=renderer.on_case_end,
            on_run_event=renderer.on_run_event,
        )
    finally:
        # Restore the terminal (stop the spinner) even on error or Ctrl-C.
        renderer.close()
        await _close_connected_mcp_tools()

    _report(console, suite, verbose=args.verbose and len(selected) == 1)

    if args.json_output is not None:
        report_payload = suite.to_dict()
        if metadata is not None:
            report_payload["metadata"] = resolved_metadata
        if not _write_json_output(console, args.json_output, report_payload):
            return 1

    return 0 if suite.status == "PASS" else 1


def cli(
    cases: Union[EvalSuite, Sequence[Case], "SearchEval", Sequence[Union[EvalSuite, "SearchEval"]]],
    *,
    db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
    judge_model: Optional[Model] = None,
    default_timeout: int = 120,
    default_suites: Optional[Sequence[str]] = None,
    argv: Optional[Sequence[str]] = None,
    mcp_tools: Optional[Sequence[Any]] = None,
    metadata: Optional[Metadata] = None,
    setup: Optional[Callable[[], Any]] = None,
) -> int:
    """Run an argparse CLI over the given cases and return the exit code.

    Exit codes: 0 all selected cases passed, 1 any failure (including a failed
    --json-output write), 2 no cases matched the selector or the run could not start. Built purely on the
    public runner API - call it from a template's __main__.py with
    `sys.exit(cli(CASES, db=my_db))`. Inside an already-running event loop, use
    `await acli(...)` instead. mcp_tools are connected in the run's loop before
    the cases and closed afterwards (see acli).
    """
    return asyncio.run(
        acli(
            cases,
            db=db,
            judge_model=judge_model,
            default_timeout=default_timeout,
            default_suites=default_suites,
            argv=argv,
            mcp_tools=mcp_tools,
            metadata=metadata,
            setup=setup,
        )
    )
