"""Documentation sites backed by coordinated PostgreSQL page storage."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncGenerator, Callable, Iterator
from functools import cached_property
from typing import TYPE_CHECKING, Any, Literal, Optional, Union, cast
from urllib.parse import urlsplit

from agno.knowledge.embedder.base import Embedder
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.page import DocumentationMarkdown, PageFileSystem, PageSearchConfig, PageSyncProgress, SyncReport
from agno.knowledge.query_transformer.base import QueryTransformer
from agno.knowledge.reranker.base import Reranker

if TYPE_CHECKING:
    from agno.db.postgres import PostgresDb
    from agno.fs import FileSystem
    from agno.vectordb.pgvector import PgVector

_Format = Literal["markdown", "fumadocs", "mintlify"]
_Validation = Callable[[int, int], None]
_Event = Union[PageSyncProgress, SyncReport]


class DocsKnowledge(Knowledge):
    """Index an llms.txt documentation site and serve its published Markdown.

    Pass a synchronous PostgresDb and the site root or llms.txt URL.
    The first read or refresh prepares storage. Call setup() or asetup()
    to validate it at startup. Reads never fetch the site.

    An explicit id keeps storage stable across renames. Supply both page_store
    and vector_db to adopt existing tables. An explicit transform replaces
    format. Custom callables require a manual index_version. Set allow_local
    only in development for HTTP on loopback or host.docker.internal.
    """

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
        embedder: Optional[Embedder] = None,
        reranker: Optional[Reranker] = None,
        query_transformer: Optional[QueryTransformer] = None,
        max_results: int = 10,
        page_search: Optional[PageSearchConfig] = None,
        transform: Optional[Callable[..., str]] = None,
        index_version: Optional[str] = None,
        allow_local: bool = False,
    ):
        from agno.db.postgres import PostgresDb
        from agno.fs import FileSystem
        from agno.fs.db import DbFileSystem
        from agno.knowledge.page._source import site_url, source_url
        from agno.vectordb.pgvector import HNSW, PgVector, SearchType

        if not isinstance(db, PostgresDb):
            raise ValueError("DocsKnowledge requires a synchronous PostgresDb")
        if vector_db is not None and embedder is not None:
            raise ValueError("Configure the embedder on the supplied vector_db instead of passing both")
        if id is not None and (not isinstance(id, str) or not id.strip()):
            raise ValueError("id must be a non-empty string")
        if type(allow_local) is not bool:
            raise ValueError("allow_local must be a boolean")
        self.url = site_url(url, allow_local, resolve_index=True)
        self._page_index_url = source_url(self.url + "/llms.txt", allow_local=allow_local)
        self._local_origin = "http://" + urlsplit(self.url).netloc if self.url.startswith("http://") else None
        self.public_url = self.url if public_url is None else site_url(public_url, self._local_origin is not None)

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

        self.id = id or "docs-" + hashlib.sha256(self.index_url.encode()).hexdigest()[:32]
        key = hashlib.sha256(self.id.encode()).hexdigest()[:32]
        if page_store is None:
            page_store = FileSystem(
                DbFileSystem(db=db, table_name="agno_docs_files", db_schema=db.db_schema),
                namespace="docs-" + key,
                max_file_bytes=4 * 1024 * 1024,
                max_namespace_bytes=256 * 1024 * 1024,
            )
        if vector_db is None:
            vector_db = PgVector(
                db=db,
                schema=db.db_schema,
                create_schema=db.create_schema,
                table_name="docs_" + key,
                search_type=SearchType.hybrid,
                # Match the page coordinator's vector candidate limit.
                vector_index=HNSW(ef_search=200),
                embedder=embedder,
            )
        super().__init__(
            content_db=db,
            name=name or self.id,
            description=description,
            vector_db=vector_db,
            page_store=page_store,
            max_results=max_results,
            reranker=reranker,
            query_transformer=query_transformer,
            page_search=page_search,
        )

    @property
    def index_url(self) -> str:
        """The normalized llms.txt URL used for discovery and storage identity."""
        return self._page_index_url

    def _catalog_filters(self, *, listing: bool = False) -> dict[str, Any]:
        if not getattr(self, "_page_ready", False):
            self.setup()
        # A display name can change independently of the published catalog.
        assert self.page_store is not None
        return {"page_namespace": self.page_store.namespace}

    async def _acatalog_filters(self, *, listing: bool = False) -> dict[str, Any]:
        if not getattr(self, "_page_ready", False):
            await self.asetup()
        return self._catalog_filters(listing=listing)

    @cached_property
    def filesystem(self) -> PageFileSystem:
        """Read-only, revision-aware page commands and chat/MCP tools."""
        return PageFileSystem(knowledge=self)

    def _refresh_args(self, reindex: bool, validate_discovery: Optional[_Validation]) -> dict[str, Any]:
        return dict(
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
        reindex: bool = False,
        validate_discovery: Optional[_Validation] = None,
        on_progress: Optional[Callable[[PageSyncProgress], None]] = None,
    ) -> SyncReport:
        """Reconcile the site. Validation runs under the namespace lock before publication."""
        if not getattr(self, "_page_ready", False):
            self.setup()
        return self.sync_pages(**self._refresh_args(reindex, validate_discovery), on_progress=on_progress)

    async def arefresh(
        self,
        *,
        reindex: bool = False,
        validate_discovery: Optional[_Validation] = None,
        on_progress: Optional[Callable[[PageSyncProgress], None]] = None,
    ) -> SyncReport:
        """Refresh on bounded workers. Both callbacks are synchronous."""
        if not getattr(self, "_page_ready", False):
            await self.asetup()
        return await self.async_sync_pages(**self._refresh_args(reindex, validate_discovery), on_progress=on_progress)

    def stream_refresh(
        self, *, reindex: bool = False, validate_discovery: Optional[_Validation] = None
    ) -> Iterator[_Event]:
        """Yield progress snapshots and a final SyncReport."""
        if not getattr(self, "_page_ready", False):
            self.setup()
        yield from self.stream_sync_pages(**self._refresh_args(reindex, validate_discovery))

    async def astream_refresh(
        self, *, reindex: bool = False, validate_discovery: Optional[_Validation] = None
    ) -> AsyncGenerator[_Event, None]:
        """Stream refresh progress. Close the iterator to cancel early."""
        if not getattr(self, "_page_ready", False):
            await self.asetup()
        events = cast(
            AsyncGenerator[_Event, None], self.astream_sync_pages(**self._refresh_args(reindex, validate_discovery))
        )
        try:
            async for event in events:
                yield event
        finally:
            await events.aclose()
