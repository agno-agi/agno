"""Managed sites backed by coordinated PostgreSQL page storage."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncGenerator, Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from functools import cached_property
from threading import Lock
from typing import TYPE_CHECKING, Any, Literal, Optional, Union, cast
from urllib.parse import urlsplit

from agno.knowledge.embedder.base import Embedder
from agno.knowledge.knowledge import _DEFAULT_MAX_PAGE_CHARS, Knowledge
from agno.knowledge.page import (
    DocumentationMarkdown,
    PageContext,
    PageEvidence,
    PageFileSystem,
    PageRefreshPreview,
    PageSearchConfig,
    PageSyncProgress,
    SearchResultFormat,
    SyncReport,
)
from agno.knowledge.query_transformer.base import QueryTransformer
from agno.knowledge.reranker.base import Reranker
from agno.knowledge.utils import _valid_knowledge_id

if TYPE_CHECKING:
    from agno.db.postgres import PostgresDb
    from agno.fs import FileSystem
    from agno.vectordb.pgvector import PgVector

_Format = Literal["markdown", "fumadocs", "mintlify"]
_Validation = Callable[[int, int], None]
_Event = Union[PageSyncProgress, SyncReport]
_SETUP_TIMEOUT = 60
# Queue one setup per collection independently of long-running refresh jobs.
_SETUP_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="knowledge-setup")


class _PageKnowledge(Knowledge):
    """Storage and refresh lifecycle shared by managed site collections."""

    _prefix = "docs"

    def context(
        self,
        *,
        max_tokens: Optional[int] = 4_000,
        include_previous_query: bool = False,
        expand_pages: Optional[bool] = None,
        max_page_chars: Optional[int] = None,
        expansion_timeout: Optional[float] = None,
        search_result_format: Optional[SearchResultFormat] = None,
        renderer: Callable[[PageEvidence], str] = PageEvidence.render,
    ) -> PageContext:
        """Search the current question and supply excerpts from distinct pages first.

        max_tokens allows four characters per estimated token, including citations
        and wrapping. The default allows 16,000 characters. Set max_tokens=None to
        disable the limit. A custom renderer runs once and its output is omitted if over budget.

        Set expand_pages=True to read full pages at their search revisions. Supplying
        max_page_chars or expansion_timeout also enables reads unless explicitly disabled.
        """
        if expand_pages is None:
            expand_pages = max_page_chars is not None or expansion_timeout is not None
        return super().context(
            max_tokens=max_tokens,
            include_previous_query=include_previous_query,
            expand_pages=expand_pages,
            max_page_chars=_DEFAULT_MAX_PAGE_CHARS if max_page_chars is None else max_page_chars,
            expansion_timeout=expansion_timeout,
            search_result_format=search_result_format,
            renderer=renderer,
        )

    def _site_url(self, url: str) -> str:
        from agno.knowledge.page._source import site_url

        return site_url(url, resolve_index=True)

    def _discovery_url(self) -> str:
        from agno.knowledge.page._source import configured_url

        return configured_url(self.url + "/llms.txt")

    def __init__(
        self,
        *,
        url: str,
        db: PostgresDb,
        public_url: Optional[str] = None,
        format: _Format = "markdown",
        id: Optional[str] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        vector_db: Optional[PgVector] = None,
        page_store: Optional[FileSystem] = None,
        namespace: Optional[str] = None,
        files_table: Optional[str] = None,
        vectors_table: Optional[str] = None,
        embedder: Optional[Embedder] = None,
        reranker: Optional[Reranker] = None,
        query_transformer: Optional[QueryTransformer] = None,
        max_results: int = 10,
        page_search: Optional[PageSearchConfig] = None,
        search_result_format: Optional[SearchResultFormat] = None,
        transform: Optional[Callable[..., str]] = None,
        index_version: Optional[str] = None,
    ):
        from agno.db.postgres import PostgresDb
        from agno.fs import FileSystem
        from agno.fs.db import DbFileSystem
        from agno.knowledge.page._coordinator import _identifier
        from agno.knowledge.page._source import site_url
        from agno.vectordb.pgvector import HNSW, PgVector, SearchType

        if not isinstance(db, PostgresDb):
            raise ValueError(f"{type(self).__name__} requires a synchronous PostgresDb")
        if page_store is not None and (namespace is not None or files_table is not None):
            raise ValueError("Configure namespace and files_table on the supplied page_store instead")
        if vector_db is not None and vectors_table is not None:
            raise ValueError("Configure vectors_table on the supplied vector_db instead")
        if namespace is not None and (not isinstance(namespace, str) or not namespace.strip()):
            raise ValueError("namespace must be a non-empty string")
        for table in (files_table, vectors_table):
            if table is not None:
                _identifier(table)
        if vector_db is not None and embedder is not None:
            raise ValueError("Configure the embedder on the supplied vector_db instead of passing both")
        if id is not None and (not isinstance(id, str) or not id.strip()):
            raise ValueError("id must be a non-empty string")
        self.url = self._site_url(url)
        self._setup_lock = Lock()
        self._pending_setup: Optional[Future[None]] = None
        self._page_ready = False
        self._page_index_url = self._discovery_url()
        self._local_origin = "http://" + urlsplit(self.url).netloc if self.url.startswith("http://") else None
        self.public_url = self.url if public_url is None else site_url(public_url)
        if self._local_origin is None and self.public_url.startswith("http://"):
            raise ValueError("A public HTTPS source requires an HTTPS public_url")

        if transform is None:
            transform = DocumentationMarkdown(profile=format)
        elif not callable(transform) or (format != "markdown" and getattr(transform, "profile", None) != format):
            raise ValueError("Provide a callable transform without a conflicting format")
        self.transform = transform
        self.format = transform.profile if isinstance(transform, DocumentationMarkdown) else format
        if index_version is None:
            if type(transform) is not DocumentationMarkdown or transform.component_renderers:
                raise ValueError("Set index_version explicitly for custom transforms or component renderers")
            index_version = transform._index_version()
        if not isinstance(index_version, str) or not index_version.strip():
            raise ValueError("index_version must be a non-empty string")
        self.index_version = index_version

        # The display name determines the public ID, but renaming a site
        # must not move its default namespace or vector table.
        storage_seed = id or self._prefix + "-" + hashlib.sha256(self.index_url.encode()).hexdigest()[:32]
        key = hashlib.sha256(storage_seed.encode()).hexdigest()[:32]
        if id is not None and not _valid_knowledge_id(id):
            # Older sites accepted any nonblank storage seed. Keep using it
            # for storage, but never put an unsafe value in a permission scope.
            id = None
        if page_store is None:
            page_store = FileSystem(
                DbFileSystem(
                    db=db,
                    table_name=f"agno_{self._prefix}_files" if files_table is None else files_table,
                    db_schema=db.db_schema,
                ),
                namespace=self._prefix + "-" + key if namespace is None else namespace,
                max_file_bytes=4 * 1024 * 1024,
                max_namespace_bytes=256 * 1024 * 1024,
            )
        if vector_db is None:
            vector_db = PgVector(
                db=db,
                schema=db.db_schema,
                create_schema=db.create_schema,
                table_name=self._prefix + "_" + key if vectors_table is None else vectors_table,
                search_type=SearchType.hybrid,
                # Match the page coordinator's vector candidate limit.
                vector_index=HNSW(ef_search=200),
                embedder=embedder,
            )
        super().__init__(
            content_db=db,
            id=id,
            name=name or storage_seed,
            description=description,
            vector_db=vector_db,
            page_store=page_store,
            max_results=max_results,
            reranker=reranker,
            query_transformer=query_transformer,
            page_search=page_search,
            search_result_format=search_result_format,
        )

    @property
    def index_url(self) -> str:
        """The normalized URL used for discovery and storage identity."""
        return self._page_index_url

    def _start_setup(self, *, force: bool) -> Optional[Future[None]]:
        from agno.utils.bounded import WorkBudget

        # Sync callers and callers on different event loops share one worker.
        with self._setup_lock:
            if self._pending_setup is not None and not self._pending_setup.done():
                return self._pending_setup
            if self._page_ready and not force:
                return None
            budget = WorkBudget(_SETUP_TIMEOUT)

            def prepare() -> None:
                # A rejected or expired submission hasn't revalidated anything.
                budget.remaining()
                self._page_ready = False
                self._pages().setup(budget=budget)

            self._pending_setup = _SETUP_EXECUTOR.submit(copy_context().run, prepare)
            return self._pending_setup

    def _ensure_page_setup(self, *, force: bool = False, timeout: float = _SETUP_TIMEOUT) -> None:
        pending = self._start_setup(force=force)
        if pending is not None:
            pending.result(timeout=min(timeout, _SETUP_TIMEOUT))

    async def _aensure_page_setup(self, *, force: bool = False) -> None:
        pending = self._start_setup(force=force)
        if pending is not None:
            # Cancelling one request must not cancel setup for the others.
            wrapped = asyncio.wrap_future(pending)
            wrapped.add_done_callback(lambda done: None if done.cancelled() else done.exception())
            await asyncio.wait_for(asyncio.shield(wrapped), timeout=_SETUP_TIMEOUT)

    def setup(self) -> None:
        """Prepare storage or revalidate a running instance."""
        self._ensure_page_setup(force=True)

    async def asetup(self) -> None:
        """Prepare or revalidate storage on a bounded worker."""
        await self._aensure_page_setup(force=True)

    async def _apublished_page_count(self) -> int:
        from agno.knowledge.page._coordinator import READ_WORKERS

        return await READ_WORKERS.run(self._pages()._count_pages, seconds=5)

    def preview_refresh(self, *, force: bool = False, reindex: bool = False) -> PageRefreshPreview:
        """Compare index links with published paths using the AgentOS count guard, without fetching page bodies."""
        from agno.knowledge.page._coordinator import PREVIEW_WORKERS

        return PREVIEW_WORKERS.run_sync(self._pages()._preview_refresh, force=force, reindex=reindex, seconds=45)

    async def apreview_refresh(self, *, force: bool = False, reindex: bool = False) -> PageRefreshPreview:
        """Preview index discovery on a bounded worker without publishing or embedding."""
        from agno.knowledge.page._coordinator import PREVIEW_WORKERS

        return await PREVIEW_WORKERS.run(self._pages()._preview_refresh, force=force, reindex=reindex, seconds=45)

    def _catalog_filters(self, *, listing: bool = False) -> dict[str, Any]:
        return {"page_scope": self._pages()._catalog_scope}

    @cached_property
    def filesystem(self) -> PageFileSystem:
        """Read-only, revision-aware page commands and chat/MCP tools."""
        return PageFileSystem(knowledge=self)

    def _refresh_args(
        self, reindex: bool, validate_discovery: Optional[_Validation], paths: Optional[list[str]] = None
    ) -> dict[str, Any]:
        return dict(
            paths=paths,
            url=self.index_url,
            public_url=self.public_url,
            transform=self.transform,
            index_version=self.index_version,
            reindex=reindex,
            validate_discovery=validate_discovery,
        )

    def refresh(
        self,
        *,
        paths: Optional[list[str]] = None,
        content_ids: Optional[list[str]] = None,
        user_id: Optional[str] = None,
        reindex: bool = False,
        validate_discovery: Optional[_Validation] = None,
        on_progress: Optional[Callable[[PageSyncProgress], None]] = None,
    ) -> SyncReport:
        """Reconcile the site using this collection's configured source; prefer this over sync_pages().

        With paths, publish only those exact pages and never prune.
        Validation runs under the namespace lock before publication. An
        incomplete_discovery error logs the reason for incomplete discovery.
        """
        if content_ids is not None or user_id is not None:
            raise ValueError("Managed collections use shared page paths")
        return self.sync_pages(**self._refresh_args(reindex, validate_discovery, paths), on_progress=on_progress)

    async def arefresh(
        self,
        *,
        paths: Optional[list[str]] = None,
        content_ids: Optional[list[str]] = None,
        user_id: Optional[str] = None,
        reindex: bool = False,
        validate_discovery: Optional[_Validation] = None,
        on_progress: Optional[Callable[[PageSyncProgress], None]] = None,
    ) -> SyncReport:
        """Refresh on bounded workers. Both callbacks are synchronous."""
        if content_ids is not None or user_id is not None:
            raise ValueError("Managed collections use shared page paths")
        return await self.async_sync_pages(
            **self._refresh_args(reindex, validate_discovery, paths), on_progress=on_progress
        )

    def stream_refresh(
        self,
        *,
        paths: Optional[list[str]] = None,
        reindex: bool = False,
        validate_discovery: Optional[_Validation] = None,
    ) -> Iterator[_Event]:
        """Yield progress snapshots and a final SyncReport."""
        yield from self.stream_sync_pages(**self._refresh_args(reindex, validate_discovery, paths))

    async def astream_refresh(
        self,
        *,
        paths: Optional[list[str]] = None,
        reindex: bool = False,
        validate_discovery: Optional[_Validation] = None,
    ) -> AsyncGenerator[_Event, None]:
        """Stream refresh progress. Close the iterator to cancel early."""
        events = cast(
            AsyncGenerator[_Event, None],
            self.astream_sync_pages(**self._refresh_args(reindex, validate_discovery, paths)),
        )
        try:
            async for event in events:
                yield event
        finally:
            await events.aclose()
