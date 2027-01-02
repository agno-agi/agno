"""Immutable results and safe errors for published documentation pages."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr
from pydantic.json_schema import SkipJsonSchema


@dataclass(frozen=True)
class _PageCountGuard:
    """A discovery check that can also run on the remaining pages before pruning."""

    check: Callable[[int, int], None]

    def __call__(self, discovered: int, published: int) -> None:
        self.check(discovered, published)


class PageSearchConfig(BaseModel):
    """Transaction-local PostgreSQL planner options for page search.

    None inherits the database setting. Custom plans allow parameterized namespace
    queries to use their partial indexes. Parallel alternative queries always use
    zero PostgreSQL parallel workers to avoid multiplying worker fan-out.
    HNSW search breadth is configured only through PgVector's HNSW.ef_search.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")
    plan_cache_mode: Optional[Literal["auto", "force_custom_plan", "force_generic_plan"]] = "force_custom_plan"
    enable_seqscan: Optional[bool] = Field(default=None, strict=True)
    parallel_setup_cost: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    parallel_tuple_cost: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False, strict=True)
    max_parallel_workers_per_gather: Optional[int] = Field(default=None, ge=0, le=1024, strict=True)
    # PostgreSQL measures this setting in blocks (normally 8 KiB), not bytes.
    min_parallel_table_scan_size: Optional[int] = Field(default=None, ge=0, le=2147483647, strict=True)


class PageError(Exception):
    code = "page_unavailable"

    def __init__(self, *, current_revision: Optional[str] = None):
        super().__init__(self.code)
        self.current_revision = current_revision


class PageNotFound(PageError):
    code = "page_not_found"


class PageChanged(PageError):
    code = "page_changed"


class SearchUnavailable(PageError):
    code = "search_unavailable"


class SyncFailed(PageError):
    code = "sync_failed"


class PageMoved(PageError):
    """A listed page redirects to a different page or another host: an alias, not a page of this source."""

    code = "page_moved"

    def __init__(self, target: str):
        super().__init__()
        self.target = target


class PageNotMarkdown(PageError):
    """A listed Markdown page answered with HTML; it is never stored as page text."""

    code = "page_not_markdown"


class PageResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    schema_version: Literal[1] = 1


class PageSourceBinding(PageResult):
    namespace: str
    filesystem: str
    catalog: str
    vectors: str
    source: Optional[str]
    revision: int


class PageSourceMigration(PageResult):
    before: PageSourceBinding
    after: PageSourceBinding
    target_source: str
    dry_run: bool
    changed: bool


class PageSourceBusy(PageError):
    code = "page_source_busy"


class PageCommandResult(PageResult):
    text: str
    # In-process status only. Keep the existing command JSON, byte budget and MCP schema.
    empty_index: SkipJsonSchema[bool] = Field(default=False, exclude=True)
    # Private, not fields: a dict field would make this frozen result unhashable.
    # Minimum visible prefix and pinned revision for each contributing page.
    _sources: dict[str, tuple[int, str]] = PrivateAttr(default_factory=dict)
    _first_file_error: Optional[str] = PrivateAttr(default=None)
    is_error: bool = False
    errors: Tuple[str, ...] = ()
    partial: bool = False
    truncated: bool = False
    continuation: Optional[str] = None
    stop_reason: Optional[str] = None

    @property
    def _read_revisions(self) -> dict[str, str]:
        return self._visible_revisions(len(self.text))

    def _visible_revisions(self, length: int) -> dict[str, str]:
        return {path: revision for path, (required, revision) in self._sources.items() if required <= length}

    def bounded(self, max_bytes: int) -> "PageCommandResult":
        """Bound the complete UTF-8 JSON value without slicing a code point."""
        if type(max_bytes) is not int or max_bytes < 1024:
            raise ValueError("max_output_bytes must be an integer of at least 1024")
        if encoded_size(self) <= max_bytes:
            return self
        # Byte clipping invalidates line-based continuation; do not skip unseen text.
        result = self.model_copy(update={"truncated": True, "continuation": None})
        low, high = 0, len(self.text)
        while low < high:
            middle = (low + high + 1) // 2
            if encoded_size(result.model_copy(update={"text": self.text[:middle]})) <= max_bytes:
                low = middle
            else:
                high = middle - 1
        result = result.model_copy(update={"text": self.text[:low]})
        if encoded_size(result) > max_bytes:
            result = result.model_copy(update={"errors": ("output_limit",), "stop_reason": "output_limit"})
        return result


class Page(PageResult):
    content_id: str
    namespace: str
    path: str
    url: str
    title: str
    revision: str
    digest: str
    index_fingerprint: str
    filesystem_version: int
    expected_chunk_count: int


class SearchHit(PageResult):
    path: str
    url: str
    title: str
    revision: str
    chunk_id: str
    content: str
    score: float
    rank: int


class SearchResult(PageResult):
    results: Tuple[SearchHit, ...] = ()
    partial: bool = False
    truncated: bool = False
    omitted_count: int = 0
    warnings: Tuple[str, ...] = ()


class PageRead(PageResult):
    path: str
    url: str
    title: str
    revision: str
    text: str
    offset: int
    next_offset: Optional[int]
    total_chars: int
    truncated: bool


class PageList(PageResult):
    pages: Tuple[Page, ...] = ()
    next_cursor: Optional[str] = None
    restart_required: bool = False


class GrepMatch(PageResult):
    path: str
    url: str
    revision: str
    line_number: int
    text: str


class GrepResult(PageResult):
    matches: Tuple[GrepMatch, ...] = ()
    complete: bool = True
    stop_reason: Optional[Literal["limit", "output_limit", "deadline"]] = None


def _discovery_block(discovered: int, published: int, *, force: bool = False) -> Optional[str]:
    if not discovered:
        return f"Refresh would keep no pages (previously {published}). Check the index and redirects to sign-in pages."
    if not force and published and discovered * 2 < published:
        unit = "page" if discovered == 1 else "pages"
        return (
            f"Refresh would keep {discovered} {unit}, less than half of {published} published pages. "
            "Check the index and page redirects."
        )
    return None


class PageRefreshPreview(PageResult):
    """Index links compared with one published snapshot. Matching paths still need inspection."""

    published: int
    discovered: int
    new: int
    potentially_removed: Optional[int]
    needs_inspection: int
    complete: bool
    issue_count: int
    errors: Tuple[str, ...] = ()
    force: bool
    reindex: bool
    shrink_blocked: Optional[bool]


class PageSyncProgress(PageResult):
    """Observer snapshot; terminal success/partial status is carried by SyncReport."""

    stage: Literal["waiting", "discovered", "publishing", "pruning"]
    discovered: int = 0
    processed: int = 0
    updated: int = 0
    deleted: int = 0
    failed: int = 0
    unknown: int = 0
    path: Optional[str] = None


class SyncReport(PageResult):
    status: Literal["unchanged", "completed", "partial"]
    discovered: int = 0
    # updated remains the total number of publications, including new pages.
    indexed: int = 0
    changed: int = 0
    updated: int = 0
    deleted: int = 0
    failed: int = 0
    unknown: int = 0
    errors: Tuple[str, ...] = ()
    # Site paths (e.g. "/guides/setup.md") of pages that failed to publish or delete
    # in this run, first 20, so callers can name them; `failed` stays the full count.
    failed_paths: Tuple[str, ...] = ()
    # Listed pages that redirect to another page or host (aliases, not pages of this source).
    # They are not failures and do not block pruning; `skipped_paths` names the first 20.
    skipped: int = 0
    skipped_paths: Tuple[str, ...] = ()


def encoded_size(value: BaseModel) -> int:
    return len(value.model_dump_json().encode("utf-8"))


def tool_error(error: Exception) -> str:
    data = {"schema_version": 1, "error": error.code if isinstance(error, PageError) else "invalid_request"}
    if isinstance(error, PageChanged) and error.current_revision:
        data["current_revision"] = error.current_revision
    return json.dumps(data)
