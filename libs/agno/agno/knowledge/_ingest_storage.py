"""Store selected website pages independently. Discovery never authorizes deletion."""

import asyncio
import hashlib
import math
import time
from contextlib import asynccontextmanager
from copy import copy
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, AsyncIterator, List, Literal, Optional, Tuple
from urllib.parse import urlsplit

from agno.knowledge.chunking.page import PageMarkdownChunking
from agno.knowledge.content import Content, ContentStatus
from agno.knowledge.document import Document
from agno.knowledge.embedder import Embedder
from agno.knowledge.reader.utils.urls import canonical_page_name, canonical_page_url
from agno.knowledge.utils import get_agno_metadata, merge_user_metadata, set_agno_metadata, strip_agno_metadata
from agno.utils.knowledge import strict_user_id_kwarg
from agno.vectordb.base import aembed_before_replace, embed_before_replace

if TYPE_CHECKING:
    from agno.knowledge.fetcher.base import PageFetcher
    from agno.knowledge.ingestion import Candidate
    from agno.knowledge.knowledge import Knowledge


class PageStorageError(ValueError):
    """A storage failure that is safe to include in an ingestion report."""


@dataclass
class _PageEmbedder:
    """How to embed one page, chosen once before any writes."""

    embedder: Optional[Embedder]
    sync: bool
    async_gateway: bool = False

    async def embed(self, chunks: List[Document]) -> None:
        if self.embedder is None:
            raise PageStorageError("This vector database requires an embedder")
        if self.sync:
            await asyncio.to_thread(embed_before_replace, chunks, self.embedder)
            return
        batch = len(chunks) if getattr(self.embedder, "enable_batch", False) else 4
        for start in range(0, len(chunks), batch):
            await aembed_before_replace(chunks[start : start + batch], self.embedder)


@asynccontextmanager
async def page_embedder(knowledge: "Knowledge", *, sync: bool) -> AsyncIterator[_PageEmbedder]:
    """A sync call owns a temporary loop. Never reuse a caller's async connection on it."""
    import httpx

    embedder = getattr(knowledge.vector_db, "embedder", None)
    if isinstance(embedder, Embedder):
        client, async_client = embedder._configured_clients()
        transport = (getattr(embedder, "client_params", None) or {}).get("http_client")
        has_sync = client is not None or isinstance(transport, httpx.Client)
        has_async = async_client is not None or isinstance(transport, httpx.AsyncClient)
        if has_sync or has_async:
            if sync and not has_sync:
                raise ValueError("Use await knowledge.aingest() with an async-only embedding client")
            use_async = not sync and has_async
            yield _PageEmbedder(embedder, sync=not use_async, async_gateway=use_async)
            return

    try:
        from agno.knowledge.embedder.azure_openai import AzureOpenAIEmbedder
        from agno.knowledge.embedder.openai import OpenAIEmbedder
    except ImportError:
        openai = False
    else:
        openai = isinstance(embedder, (OpenAIEmbedder, AzureOpenAIEmbedder))

    if embedder is None or not openai:
        # Native sync methods can reuse connections across calls. Custom
        # embedders may implement just the async interface.
        method = getattr(type(embedder), "get_embedding_and_usage", None)
        yield _PageEmbedder(embedder, sync=sync and method not in (None, Embedder.get_embedding_and_usage))
        return

    # The default OpenAI batch API is async. Only this run may use or close
    # the SDK client it creates, including when a previous search warmed a cache.
    local = copy(embedder)
    local.async_client = None
    local.enable_batch = True
    retries = 0 if knowledge.max_embedding_retries else 1
    local.client_params = {"timeout": 30, "max_retries": retries, **(local.client_params or {})}
    try:
        yield _PageEmbedder(local, sync=False)
    finally:
        if local.async_client:
            await local.async_client.close()


def _chunks(document: Document) -> List[Document]:
    # Preserve headings and fenced code. On long pages with many small headings,
    # pack sections together before rejecting the page for its embedding cost.
    # PageMarkdownChunking repeats the page title in each section. Disable
    # heading splits before an untrusted page can amplify a long title.
    headings = [line for line in document.content.splitlines() if line.startswith(("# ", "## ", "#\t", "##\t"))]
    split_level = 0 if len(headings) > 32 or any(len(line) > 512 for line in headings) else 2
    chunks = PageMarkdownChunking(split_level=split_level).chunk(document)
    if len(chunks) > 32:
        chunks = PageMarkdownChunking(chunk_size=3000, split_level=0).chunk(document)
    if not chunks:
        raise PageStorageError("Page contains no indexable text")
    header = f"Source: {document.meta_data['url']}\n\n"
    limit = 4000 - len(header)
    if limit < 1:
        raise PageStorageError("Page URL is too long")
    result: List[Document] = []
    for chunk in chunks:
        # PageMarkdownChunking keeps long lines intact. Split those exceptional
        # chunks here so minified examples also fit the embedding budget.
        for start in range(0, len(chunk.content), limit):
            if len(result) >= 32:
                raise PageStorageError("Page exceeds the 32 chunk limit")
            content = header + chunk.content[start : start + limit]
            index = len(result) + 1
            meta = dict(chunk.meta_data, chunk=index, chunk_size=len(content))
            result.append(replace(chunk, id=f"{document.id}_{index}", content=content, meta_data=meta))
    return result


def _page_scope(knowledge: "Knowledge", user_id: Optional[str]) -> Content:
    return Content(user_id=user_id, metadata={"_agno": {"website_ingest": knowledge.name or ""}})


def page_id(knowledge: "Knowledge", url: str, user_id: Optional[str]) -> str:
    """Reproduce the page's identity before a single-URL refresh."""
    from agno.utils.string import generate_id

    doc = Document(content="", meta_data={"url": url})
    return generate_id(knowledge._build_document_content_hash(doc, _page_scope(knowledge, user_id)))


def _fetcher_name(fetcher: "PageFetcher") -> str:
    return f"{type(fetcher).__module__}.{type(fetcher).__qualname__}"


def _check_direct_refresh(page: Content, fetcher: Optional["PageFetcher"] = None) -> None:
    if fetcher is not None and get_agno_metadata(page.metadata, "collection_fetcher") == _fetcher_name(fetcher):
        return
    # Older rows recorded only the extractor. A custom provider can also
    # return the default extractor label, so record the caller's choice.
    custom = get_agno_metadata(page.metadata, "custom_fetcher")
    if custom or get_agno_metadata(page.metadata, "extractor") not in (None, "markdown", "httpx"):
        raise PageStorageError("Refresh this page with knowledge.ingest() and its original page_fetcher")


def _alternate_url(page: Content) -> Optional[str]:
    """Earlier rows only recorded the Markdown URL used to fetch the rendered page."""
    alternate = get_agno_metadata(page.metadata, "alternate_url") or get_agno_metadata(page.metadata, "fetch_url")
    if isinstance(alternate, str):
        url = canonical_page_url(alternate)
        if url != get_agno_metadata(page.metadata, "source_url"):
            return url
    return None


def refresh_url(page: Content, *, fetcher: Optional["PageFetcher"] = None) -> str:
    """Only a recorded equivalent of the original page can be refreshed."""
    from agno.knowledge.reader._website_ingest import _rendered_url

    _check_direct_refresh(page, fetcher)
    source = get_agno_metadata(page.metadata, "source_url")
    target = get_agno_metadata(page.metadata, "fetch_url") or source
    if isinstance(target, str):
        url = canonical_page_url(target)
        if url == source or (
            url == _alternate_url(page) and (_rendered_url(url) == source or _rendered_url(source) == url)
        ):
            return target
    raise PageStorageError("Refresh URL does not match this page")


async def resolve_page(
    knowledge: "Knowledge", page: "Candidate", user_id: Optional[str], *, single_page: bool = False
) -> None:
    """Keep the first page ID when an index links a rendered URL to its Markdown."""
    from agno.knowledge.reader._website_ingest import _rendered_url

    candidates: Tuple[str, ...]
    if page.markdown_url:
        markdown = canonical_page_url(page.markdown_url)
        rendered = _rendered_url(markdown)
        if page.url == rendered:
            # Discovery established the pair. Reuse an earlier standalone Markdown row.
            existing = await knowledge.aget_content_by_id(page_id(knowledge, markdown, user_id), user_id=user_id)
            if existing:
                page.url = markdown
                # Never divert future refreshes away from an independent HTML row.
                if not await knowledge.aget_content_by_id(page_id(knowledge, rendered, user_id), user_id=user_id):
                    page.alternate_url = rendered
            else:
                page.alternate_url = markdown
            return
        candidates = (rendered,)
    else:
        index = page.url + "/index.md"
        candidates = (page.url + ".md", index) if urlsplit(page.url).path else (index,)

    # Only the canonical report URL follows the stored source. Explicit .md,
    # trailing slash and index.html requests still fetch the URL supplied.
    use_stored = single_page and not page.markdown_url and page.fetch_url == page.url
    # A matching filename alone is insufficient evidence of equivalence.
    for candidate in candidates:
        row = await knowledge.aget_content_by_id(page_id(knowledge, candidate, user_id), user_id=user_id)
        if row and page.url == _alternate_url(row):
            page.url = candidate
            break
    if use_stored:
        existing = await knowledge.aget_content_by_id(page_id(knowledge, page.url, user_id), user_id=user_id)
        if existing:
            page.fetch_url = refresh_url(existing)


async def _page_row(
    knowledge: "Knowledge", document: Document, user_id: Optional[str]
) -> Tuple[Content, Optional[Content]]:
    # Include the knowledge name in the per-URL hash, independently of the seed,
    # selection instructions and mutable page title. No site row owns these pages.
    scope = _page_scope(knowledge, user_id)
    url = document.meta_data["url"]
    document.meta_data["source"] = "website_ingest"
    page, *_ = knowledge._prepare_page_child(scope, url, [document])
    assert page.id and page.metadata
    page.metadata["_agno"].pop("parent_id")
    page.metadata = set_agno_metadata(page.metadata, "knowledge_name", knowledge.name or "")
    previous = await knowledge.aget_content_by_id(page.id, user_id=user_id)
    if previous:
        if (
            previous.user_id != user_id
            or get_agno_metadata(previous.metadata, "source_type") != "website_ingest"
            or get_agno_metadata(previous.metadata, "source_url") != url
        ):
            raise PageStorageError("Conflicting website content row")
        page.metadata = set_agno_metadata(page.metadata, "last_refreshed_at", int(time.time()))
        page.name = previous.name or page.name
        page.created_at = previous.created_at
        page.description = previous.description
        page.metadata = merge_user_metadata(strip_agno_metadata(previous.metadata), page.metadata)
    return page, previous


def _set_page_source(
    page: Content,
    previous: Optional[Content],
    source: "Candidate",
    fetcher_override: bool,
    fetcher: Optional["PageFetcher"],
) -> str:
    """Keep the exact source and rendered link even when the first download fails."""
    fetch_url = source.fetch_url or source.url
    alternate_url = source.alternate_url
    citation_url = source.fallback_url if alternate_url else None
    if previous:
        alternate_url = alternate_url or _alternate_url(previous)
        if not citation_url and fetch_url.endswith(".md"):
            citation_url = get_agno_metadata(previous.metadata, "citation_url") or source.url
    if alternate_url:
        page.metadata = set_agno_metadata(page.metadata, "alternate_url", alternate_url)
    if fetcher_override or fetcher is not None:
        page.metadata = set_agno_metadata(page.metadata, "custom_fetcher", True)
        if not fetcher_override and fetcher is not None:
            page.metadata = set_agno_metadata(page.metadata, "collection_fetcher", _fetcher_name(fetcher))
    citation_url = citation_url or fetch_url
    page.metadata = set_agno_metadata(page.metadata, "fetch_url", fetch_url)
    page.metadata = set_agno_metadata(page.metadata, "citation_url", citation_url)
    return citation_url


async def record_failure(
    knowledge: "Knowledge",
    *,
    source: "Candidate",
    error: str,
    user_id: Optional[str] = None,
    fetcher_override: bool = False,
) -> None:
    """Keep the last searchable revision and its digest after an unsuccessful refresh."""
    page, previous = await _page_row(knowledge, Document(content="", meta_data={"url": source.url}), user_id)
    if previous and previous.status == ContentStatus.COMPLETED:
        page = previous
        page.updated_at = int(time.time())
    else:
        _set_page_source(page, previous, source, fetcher_override, knowledge.fetcher)
        page.status = ContentStatus.FAILED
        page.status_message = error
    if previous:
        page.metadata = set_agno_metadata(page.metadata, "last_refreshed_at", int(time.time()))
    page.metadata = set_agno_metadata(page.metadata, "last_error", error)
    await knowledge._ainsert_contents_db(page)


async def store_page(
    knowledge: "Knowledge",
    *,
    source: "Candidate",
    title: str,
    text: str,
    extractor: str,
    user_id: Optional[str] = None,
    fetcher_override: bool = False,
    embeddings: _PageEmbedder,
) -> Literal["indexed", "updated", "skipped"]:
    """Publish one complete page. Failed writes never earn a new catalog digest."""
    vectors = knowledge.vector_db
    assert vectors is not None
    url = source.url
    parts = urlsplit(url)
    doc = Document(
        name=canonical_page_name(url),
        content=text,
        meta_data={"url": url, "title": title, "path": parts.path, "host": parts.hostname, "extractor": extractor},
    )
    page, previous = await _page_row(knowledge, doc, user_id)
    if previous and not fetcher_override:
        _check_direct_refresh(previous, knowledge.fetcher)
    citation_url = _set_page_source(page, previous, source, fetcher_override, knowledge.fetcher)
    if not title:
        # A single-page refresh has no index or navigation link to supply a title.
        title = (get_agno_metadata(previous.metadata, "title") if previous else None) or url
        doc.meta_data["title"] = title
        page.metadata = set_agno_metadata(page.metadata, "title", title)
    assert page.id and page.content_hash
    digest = get_agno_metadata(page.metadata, "content_digest")
    published = previous is not None and previous.status == ContentStatus.COMPLETED
    publish = getattr(vectors, "_replace_ingested_page", None)
    # Atomic adapters replace by page ID and stamp vectors with the revision.
    # If the process dies before the catalog commit, a stale digest cannot skip
    # the next refresh. Other stores only support the first write.
    content_hash = page.content_hash
    if publish is not None:
        revision = f"{page.id}:{digest}:{title}"
        if citation_url != url:
            revision += f"\0{citation_url}"
        content_hash = hashlib.sha256(revision.encode()).hexdigest()
    if (
        previous
        and published
        and get_agno_metadata(previous.metadata, "content_digest") == digest
        and get_agno_metadata(previous.metadata, "title") == title
        and (get_agno_metadata(previous.metadata, "citation_url") or url) == citation_url
    ):
        if await asyncio.to_thread(knowledge._should_skip, content_hash, True, user_id):
            page.status = ContentStatus.COMPLETED
            await knowledge._ainsert_contents_db(page, vectors_indexed=True)
            return "skipped"

    if publish is None and (published or await asyncio.to_thread(knowledge._should_skip, content_hash, True, user_id)):
        # Ordinary upserts may delete live chunks before embedding their replacements.
        raise PageStorageError("This vector database cannot safely replace an existing page")

    doc.id = page.id
    doc.meta_data["url"] = citation_url
    chunks = await asyncio.to_thread(_chunks, doc)
    knowledge._prepare_documents_for_insert(chunks, page.id, calculate_sizes=True)
    filters = {k: v for k, v in (strip_agno_metadata(page.metadata) or {}).items() if k not in chunks[0].meta_data}

    # Insert-only stores normally embed synchronously. An async gateway must
    # supply the vectors itself, without a second request through a default client.
    write = vectors.insert
    if publish is None and embeddings.async_gateway:
        write = getattr(vectors, "_insert_preembedded", None)
        if write is None:
            raise PageStorageError("This vector database requires a synchronous embedding client")

    if publish is not None or embeddings.async_gateway:
        error, _ = await knowledge._aretry_vector_write(lambda: embeddings.embed(chunks), page, idempotent=True)
        if error:
            raise error
        dimensions = getattr(vectors, "dimensions", None) or getattr(embeddings.embedder, "dimensions", None)
        for chunk in chunks:
            if (
                not chunk.embedding
                or (dimensions is not None and len(chunk.embedding) != dimensions)
                or not all(math.isfinite(x) for x in chunk.embedding)
            ):
                raise PageStorageError("Missing or invalid page embedding")

    # Finish an in-flight vector write and its catalog update together on
    # cancellation. Use the same client as creation and content_hash_exists
    # for stores whose sync and async clients own separate local databases.
    async def commit() -> None:
        if publish is None:
            await asyncio.to_thread(write, content_hash, chunks, filters, **strict_user_id_kwarg(write, user_id))
            # Some insert-only adapters log write failures without raising.
            if not await asyncio.to_thread(knowledge._should_skip, content_hash, True, user_id):
                raise PageStorageError("The vector database did not confirm the write")
        else:
            await asyncio.to_thread(publish, content_hash, chunks, filters, user_id=user_id)
        page.status = ContentStatus.COMPLETED
        await knowledge._ainsert_contents_db(page, vectors_indexed=True)

    task = asyncio.create_task(commit())
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise
    return "updated" if published else "indexed"
