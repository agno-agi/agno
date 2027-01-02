"""Evaluate retrieval independently of generation."""

from __future__ import annotations

import asyncio
import inspect
import json
import math
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from functools import partial
from time import perf_counter
from typing import TYPE_CHECKING, Any, Callable, Literal, Mapping, Optional, Sequence, Union, overload
from uuid import uuid4

from agno.eval._corpus import validate_corpus
from agno.eval._report import Metadata, knowledge_info, resolve_metadata, safe_data
from agno.eval.metrics import (
    MRR,
    CompletionTime,
    Cost,
    ErrorRate,
    FirstText,
    HitRate,
    Latency,
    Metric,
    MetricResult,
    TermCoverage,
    ToolCalls,
)
from agno.tools import Function, Toolkit
from agno.tools.toolkit import prepare_invocation

if TYPE_CHECKING:
    from typing_extensions import TypedDict, Unpack

    from agno.eval.comparison import SuiteComparison
    from agno.eval.repeat import RepeatedResult
    from agno.eval.suite import Case

    class _SearchOptions(TypedDict, total=False):
        tag: Optional[str]
        name: Optional[str]
        limit: Optional[int]
        workers: Optional[int]
        on_case_end: Optional[Callable[[SearchCase, SearchCaseResult], Any]]


Identifier = Union[str, int]


def _identifier(value: Any) -> Identifier:
    if type(value) is int or (isinstance(value, str) and value.strip()):
        return value
    raise ValueError("expected a non-empty string or integer identifier")


def _tags(tags: Sequence[str]) -> tuple[str, ...]:
    if isinstance(tags, str) or not isinstance(tags, Sequence):
        raise TypeError("tags must be a sequence of tag names")
    if any(not isinstance(t, str) or not t.strip() or t != t.strip() for t in tags):
        raise ValueError("tags must be nonblank strings without surrounding whitespace")
    return tuple(dict.fromkeys(tags))


def _first_rank(ranked: Sequence[Identifier], expected: Sequence[Identifier]) -> Optional[int]:
    return next((i for i, key in enumerate(ranked, 1) if key in expected), None)


@dataclass(frozen=True)
class SearchCase:
    query: str
    expected: Sequence[Identifier]
    name: Optional[str] = None
    tags: Sequence[str] = ()
    metadata: Optional[dict[str, Any]] = None
    expect_empty: bool = False

    @classmethod
    def from_cases(cls, cases: Sequence[Case]) -> tuple[SearchCase, ...]:
        """Project only labeled text cases without resolving or running any target."""
        rows = []
        for case in cases:
            if not case.retrieval or not case.retrieval.sources:
                continue
            if not isinstance(case.input, str):
                raise TypeError(f"case {case.name!r}: search requires text input")
            rows.append(cls(case.input, case.retrieval.sources, name=case.name, tags=case.tags))
        if not rows:
            raise ValueError("no cases with retrieval sources")
        return tuple(rows)

    def __init__(
        self,
        query: str,
        expected: Union[Identifier, Sequence[Identifier]],
        name: Optional[str] = None,
        tags: Sequence[str] = (),
        metadata: Optional[dict[str, Any]] = None,
        expect_empty: bool = False,
    ) -> None:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("empty query")
        if type(expect_empty) is not bool:
            raise ValueError("expect_empty must be a boolean")
        keys = expected if isinstance(expected, (list, tuple)) else (expected,)
        if not keys:
            raise ValueError("expected must contain one or more identifiers")
        object.__setattr__(self, "query", query)
        object.__setattr__(self, "expected", tuple(_identifier(key) for key in keys))
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "tags", _tags(tags))
        object.__setattr__(self, "metadata", metadata)
        object.__setattr__(self, "expect_empty", expect_empty)


@dataclass
class SearchCaseResult:
    query: str
    expected: Sequence[Identifier]
    name: Optional[str]
    tags: Sequence[str]
    metadata: Optional[dict[str, Any]]
    expect_empty: bool
    ranked: list[Identifier]
    first_rank: Optional[int]
    latency_ms: float
    error: Optional[str]
    scores: list[Optional[float]] = field(default_factory=list)


@dataclass
class SearchEvalResult:
    id: str
    name: Optional[str]
    timestamp: str
    results: list[SearchCaseResult]
    measurements: list[MetricResult]
    by_tag: dict[str, list[MetricResult]]
    duration_seconds: float
    sampled: bool
    corpus_revision: Optional[str]
    metadata: dict[str, Any]
    configuration: dict[str, Any]
    error: Optional[str] = None
    run_id: str = field(default_factory=lambda: str(uuid4()))

    def compare(self, baseline: SearchEvalResult) -> SuiteComparison:
        """Compare recorded search results without calling search again."""
        from agno.eval.comparison import compare_saved

        return compare_saved(self.to_dict(), baseline.to_dict())

    @property
    def would_pass(self) -> Optional[bool]:
        if self.sampled:
            return None
        return self.status == "PASS"

    @property
    def _has_successful_search(self) -> bool:
        return any(not row.expect_empty and row.error is None for row in self.results)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def error_count(self) -> int:
        return sum(row.error is not None for row in self.results)

    @property
    def failures(self) -> list[MetricResult]:
        return [m for m in self.measurements if m.passed is False]

    @property
    def status(self) -> str:
        if self.error or (self.error_count and all(r.error for r in self.results if not r.expect_empty)):
            return "ERROR"
        # A sample enforces no thresholds, so no ErrorRate limit can judge its errors.
        if self.sampled and self.error_count:
            return "ERROR"
        # An ErrorRate limit decides how many failed searches are acceptable. Without one, any is an error.
        if self.error_count and not any(m.name == "ErrorRate" and m.passed is not None for m in self.measurements):
            return "ERROR"
        if self.failures:
            return "FAIL"
        return "PASS" if self._has_successful_search else "ERROR"

    def misses(self, k: int) -> list[SearchCaseResult]:
        """Includes near misses (first_rank > k), complete misses and search errors."""
        return [r for r in self.results if not r.expect_empty and (r.first_rank is None or r.first_rank > k)]

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "total": self.total,
            "error_count": self.error_count,
            "status": self.status,
            "failures": [asdict(m) for m in self.failures],
            "misses": {
                str(m.parameters["k"]): [r.query for r in self.misses(m.parameters["k"])]
                for m in self.measurements
                if "k" in m.parameters
            },
        }


def _get(obj: Any, key: str) -> Any:
    return obj.get(key) if isinstance(obj, Mapping) else getattr(obj, key, None)


class _QueueTimeout(TimeoutError):
    """All available workers are still busy after earlier timeouts."""


class _ResultError(ValueError):
    """Only evaluator-owned diagnostics may be included in the report."""


def _check_error(raw: Any) -> None:
    if any(_get(raw, key) for key in ("error", "errors", "is_error", "tool_call_error")):
        raise _ResultError("search returned an error payload")


def _payload(raw: Any) -> Any:
    _check_error(raw)
    if hasattr(raw, "structured_content"):
        raw = raw.structured_content if raw.structured_content is not None else raw.content
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            # A custom adapter may accept arbitrary text.
            return raw
    _check_error(raw)
    return raw


def _results(raw: Any, adapter: Optional[Callable[[Any], Sequence[Any]]]) -> Sequence[Any]:
    payload = _payload(raw)
    raw = _payload(adapter(raw)) if adapter is not None else payload
    if not isinstance(raw, (list, tuple)):
        raw = _get(raw, "results")
    if not isinstance(raw, (list, tuple)):
        raise _ResultError("expected a sequence or a results collection")
    return raw


def _positive(value: int, label: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _is_vector_search(search: Any) -> bool:
    """Identify direct and Knowledge-backed vector searches that may delegate to threads."""
    from agno.vectordb.base import VectorDb

    owner = getattr(search, "__self__", None)
    if isinstance(owner, VectorDb):
        return search == owner.async_search
    return (
        isinstance(getattr(owner, "vector_db", None), VectorDb)
        and getattr(owner, "page_store", None) is None
        and search == getattr(owner, "asearch", None)
    )


class SearchEval:
    """Evaluate a knowledge source, positional search callable or registered tool.

    Tools receive query by keyword. Use tool_name to select a multi-tool Toolkit,
    or a callable adapter for a different signature. Corpus checks are opt-in.
    """

    def __init__(
        self,
        *,
        cases: Sequence[Union[SearchCase, dict[str, Any]]],
        knowledge: Any = None,
        search: Optional[Union[Callable[[str], Any], Function, Toolkit]] = None,
        tool_name: Optional[str] = None,
        id: str = "search",
        name: Optional[str] = None,
        match_on: Union[str, Callable[[Any], Identifier], None] = None,
        deduplicate: bool = True,
        result_adapter: Optional[Callable[[Any], Sequence[Any]]] = None,
        metrics: Optional[Sequence[Metric]] = None,
        workers: int = 4,
        timeout: float = 30,
        queue_timeout: float = 30,
        corpus: Any = None,
        max_corpus_chars: int = 64_000_000,
        corpus_timeout: float = 300,
        metadata: Optional[Metadata] = None,
    ) -> None:
        if (knowledge is None) == (search is None):
            raise ValueError("provide exactly one of knowledge or search")
        search_fn = (
            search if search is not None else getattr(knowledge, "asearch", None) or getattr(knowledge, "search", None)
        )
        if tool_name is not None and not isinstance(search, Toolkit):
            raise ValueError("tool_name requires a Toolkit")
        if isinstance(search, Toolkit) and (tool_name is not None or not callable(search)):
            prepare_invocation(search, tool_name, {}, timeout=timeout)
        if not callable(search_fn) and not isinstance(search_fn, (Function, Toolkit)):
            raise ValueError("search must be callable or a registered Function or Toolkit")
        self.search: Union[Callable[[str], Any], Function, Toolkit] = search_fn
        self.tool_name = tool_name
        if match_on is not None and not (callable(match_on) or isinstance(match_on, str) and match_on.strip()):
            raise ValueError("match_on must be a field name or callable")
        self.id, self.name, self.metadata = id, name, metadata
        if type(deduplicate) is not bool:
            raise ValueError("deduplicate must be a boolean")
        self.match_on, self.deduplicate, self.result_adapter = match_on, deduplicate, result_adapter
        self._pages = getattr(knowledge, "page_store", None) is not None
        self._knowledge = knowledge is not None
        self._source = knowledge
        self.workers = _positive(workers, "workers")
        for seconds in (timeout, queue_timeout, corpus_timeout):
            if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("timeouts must be positive seconds")
        self.queue_timeout = queue_timeout
        self.timeout, self.corpus_timeout = timeout, corpus_timeout
        self.corpus, self.max_corpus_chars = corpus, _positive(max_corpus_chars, "max_corpus_chars")
        self.metrics = tuple(metrics) if metrics is not None else (HitRate(5), MRR(10), Latency(), ErrorRate())
        if not self.metrics or not cases or not id:
            raise ValueError("search requires an id, cases and metrics")
        for metric in self.metrics:
            if isinstance(metric, (FirstText, CompletionTime, Cost, ToolCalls, TermCoverage)):
                raise ValueError(f"{type(metric).__name__} requires an EvalSuite")
        # Comparisons pair cases by name, or by query when a case has no name.
        keys = set()
        seen = set()
        dataset = []
        for item in cases:
            case = SearchCase(**item) if isinstance(item, dict) else item
            if case.name is not None:
                if not case.name.strip() or case.name != case.name.strip() or case.name in keys:
                    raise ValueError(f"empty or duplicate search case name: {case.name!r}")
            else:
                key = case.query.strip().casefold()
                if key in seen or case.query in keys:
                    raise ValueError(f"duplicate query: {case.query}")
                seen.add(key)
            keys.add(case.name or case.query)
            if self._pages and match_on is None:
                from agno.knowledge.page import to_page_path, to_site_path

                case = replace(case, expected=[to_site_path(to_page_path(_site(key))) for key in case.expected])
            dataset.append(case)
        self.cases = tuple(dataset)

    def select(
        self,
        *,
        tag: Optional[str] = None,
        name: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> tuple[SearchCase, ...]:
        selected = tuple(c for c in self.cases if (tag is None or tag in c.tags) and (name is None or name == c.name))
        if limit is not None and _positive(limit, "limit") < len(selected):
            return tuple(selected[i * len(selected) // limit] for i in range(limit))
        return selected

    def _key(self, item: Any) -> Identifier:
        if callable(self.match_on):
            return _identifier(self.match_on(item))
        if self.match_on:
            return _identifier(_get(item, self.match_on))
        if self._pages:
            from agno.knowledge.page import to_site_path

            return to_site_path(_site(_get(_get(item, "meta_data"), "path")))
        if self._knowledge and _get(item, "content_id") is not None:
            return _identifier(_get(item, "content_id"))
        return _identifier(_get(item, "id"))

    def _search_call(self, query: str) -> Callable[[], Any]:
        search = self.search
        if callable(search) and self.tool_name is None:
            # Existing callable adapters, including subclasses, take a positional argument.
            return partial(search, query)
        assert isinstance(search, (Function, Toolkit))
        return prepare_invocation(search, self.tool_name, {"query": query}, timeout=self.timeout)

    async def _execute(self, query: str, pool: ThreadPoolExecutor, capacity: asyncio.Semaphore) -> Any:
        """Release the acquired slot only when its underlying work has finished."""
        from agno.vectordb.base import strict_search

        work: Optional[asyncio.Future[Any]] = None
        try:
            with strict_search():
                call = self._search_call(query)
                if inspect.iscoroutinefunction(call):
                    if not _is_vector_search(self.search):
                        return await asyncio.wait_for(call(), self.timeout)
                    # Cancelling a vector adapter's to_thread waiter hides the
                    # running query. Retain its task to observe actual completion.
                    work = asyncio.ensure_future(call())
                else:
                    work = asyncio.get_running_loop().run_in_executor(pool, copy_context().run, call)

                start = perf_counter()
                raw = await asyncio.wait_for(asyncio.shield(work), self.timeout)
                if inspect.isawaitable(raw):
                    return await asyncio.wait_for(raw, self.timeout - (perf_counter() - start))
                return raw
        finally:
            if work is None or work.done():
                capacity.release()
            else:
                # Consume late exceptions without changing the recorded timeout.
                asyncio.gather(work, return_exceptions=True).add_done_callback(lambda _: capacity.release())

    async def _one(self, case: SearchCase, pool: ThreadPoolExecutor, capacity: asyncio.Semaphore) -> SearchCaseResult:
        start = perf_counter()
        error = None
        ranked = []
        try:
            try:
                await asyncio.wait_for(capacity.acquire(), self.queue_timeout)
            except asyncio.TimeoutError as exc:
                raise _QueueTimeout from exc
            start = perf_counter()
            raw = await self._execute(case.query, pool, capacity)
            elapsed = perf_counter() - start
            items = _results(raw, self.result_adapter)
            for position, item in enumerate(items, 1):
                try:
                    ranked.append(self._key(item))
                except Exception as exc:
                    raise _ResultError(f"invalid identifier at result {position}") from exc
            if self.deduplicate:
                ranked = list(dict.fromkeys(ranked))
        except Exception as exc:
            elapsed = perf_counter() - start
            ranked = []
            if isinstance(exc, _QueueTimeout):
                error = "TimeoutError waiting for a search worker"
            elif isinstance(exc, _ResultError):
                error = f"ValueError: {exc}"
            else:
                error = type(exc).__name__
        first = _first_rank(ranked, case.expected)
        row = SearchCaseResult(
            case.query,
            case.expected,
            case.name,
            case.tags,
            safe_data(case.metadata),
            case.expect_empty,
            ranked,
            first,
            round(elapsed * 1000, 3),
            error,
        )
        failed = []
        for metric in self.metrics:
            try:
                row.scores.append(metric.score(row))
            except Exception as exc:
                row.scores.append(None)
                failed.append(f"metric: {type(metric).__name__} {type(exc).__name__}: {exc}")
        if failed:
            self._fail(row, "; ".join(failed))
        return row

    def _fail(self, row: SearchCaseResult, message: str) -> None:
        row.error = "; ".join(part for part in (row.error, safe_data(message)) if part)
        row.scores = [m.score(row) if isinstance(m, ErrorRate) else s for m, s in zip(self.metrics, row.scores)]

    @overload
    async def arun(self, *, repeat: Literal[1] = 1, **kwargs: Unpack[_SearchOptions]) -> SearchEvalResult: ...

    @overload
    async def arun(
        self, *, repeat: int, **kwargs: Unpack[_SearchOptions]
    ) -> Union[SearchEvalResult, RepeatedResult]: ...

    async def arun(
        self,
        *,
        tag: Optional[str] = None,
        name: Optional[str] = None,
        limit: Optional[int] = None,
        workers: Optional[int] = None,
        on_case_end: Optional[Callable[[SearchCase, SearchCaseResult], Any]] = None,
        repeat: int = 1,
    ) -> Union[SearchEvalResult, RepeatedResult]:
        """Repeat the selected searches with the same worker limit across rounds."""
        if _positive(repeat, "repeat") > 1:
            from agno.eval.repeat import RepeatedResult
            from agno.eval.runner import arun_evals

            reports = await arun_evals(
                [self], repeat=repeat, tag=tag, name=name, limit=limit, workers=workers, on_case_end=on_case_end
            )
            report = reports.results[self.id]
            assert isinstance(report, RepeatedResult)
            return report
        return await self._arun(tag=tag, name=name, limit=limit, workers=workers, on_case_end=on_case_end)

    async def _arun(
        self,
        *,
        tag: Optional[str],
        name: Optional[str],
        limit: Optional[int],
        workers: Optional[int],
        on_case_end: Optional[Callable[[SearchCase, SearchCaseResult], Any]],
        catalogs: Optional[dict[int, Any]] = None,
        selected: Optional[tuple[SearchCase, ...]] = None,
        capacity: Optional[asyncio.Semaphore] = None,
    ) -> SearchEvalResult:
        from agno.eval.suite import _call_presentation_hook

        timestamp = datetime.now(timezone.utc).isoformat()
        start = perf_counter()
        if selected is None:
            selected = self.select(tag=tag, name=name, limit=limit)
        if not selected or all(case.expect_empty for case in selected):
            raise ValueError("no retrievable cases selected")
        count = self.workers if workers is None else _positive(workers, "workers")
        # Thresholds still apply when a selection covers the whole dataset.
        sampled = len(selected) < len(self.cases)
        metadata = await resolve_metadata(self.metadata)
        revision = None
        if self.corpus is not None:
            revision = await asyncio.wait_for(
                validate_corpus(selected, self.corpus, self.max_corpus_chars, catalogs), self.corpus_timeout
            )

        pool = ThreadPoolExecutor(max_workers=count)
        # Queue ordinary cases without a deadline. Only waiting for threads
        # left behind by a previous timeout counts against queue_timeout.
        slots = asyncio.Semaphore(count)
        capacity = capacity or asyncio.Semaphore(count)

        async def run_one(case: SearchCase) -> SearchCaseResult:
            async with slots:
                row = await self._one(case, pool, capacity)
                if on_case_end:
                    try:
                        _call_presentation_hook(on_case_end, case, row)
                    except Exception as exc:
                        self._fail(row, f"hook: on_case_end {type(exc).__name__}: {exc}")
                return row

        tasks = [asyncio.create_task(run_one(case)) for case in selected]
        try:
            rows = list(await asyncio.gather(*tasks))
        finally:
            for task in tasks:
                task.cancel()
            pool.shutdown(wait=False, cancel_futures=True)
            await asyncio.gather(*tasks, return_exceptions=True)

        groups: dict[str, list[SearchCaseResult]] = {}
        for row in rows:
            for label in row.tags:
                groups.setdefault(label, []).append(row)
        measured = [m.measure(rows, i, gate=not sampled) for i, m in enumerate(self.metrics)]
        by_tag = {
            key: [m.measure(group, i, gate=False) for i, m in enumerate(self.metrics)] for key, group in groups.items()
        }
        return SearchEvalResult(
            self.id,
            self.name,
            timestamp,
            rows,
            measured,
            by_tag,
            perf_counter() - start,
            sampled,
            revision,
            metadata,
            {
                "type": "SearchEval",
                "filtered": [c.name or c.query for c in self.cases if c not in selected],
                "search_backend": "knowledge" if self._knowledge else "callable",
                **knowledge_info(self._source),
                **({"validation_corpus": knowledge_info(self.corpus)} if self.corpus is not None else {}),
                "workers": count,
                "limit": limit,
                "tag": tag,
                "name": name,
                "timeout_seconds": self.timeout,
                "queue_timeout_seconds": self.queue_timeout,
                "deduplicate": self.deduplicate,
                "match_on": self.match_on
                if isinstance(self.match_on, str)
                else "callable"
                if self.match_on
                else "path"
                if self._pages
                else "content_id or id"
                if self._knowledge
                else "id",
            },
        )

    @overload
    def run(self, *, repeat: Literal[1] = 1, **kwargs: Unpack[_SearchOptions]) -> SearchEvalResult: ...

    @overload
    def run(self, *, repeat: int, **kwargs: Unpack[_SearchOptions]) -> Union[SearchEvalResult, RepeatedResult]: ...

    def run(self, *, repeat: int = 1, **kwargs: Any) -> Union[SearchEvalResult, RepeatedResult]:
        return asyncio.run(self.arun(repeat=repeat, **kwargs))


def _site(key: Any) -> str:
    if not isinstance(key, str):
        raise ValueError("expected a page path")
    return key
