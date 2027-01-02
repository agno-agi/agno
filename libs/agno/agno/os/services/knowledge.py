"""Shared knowledge execution for native refresh and Super Agent."""

import asyncio
import inspect
import json
from functools import partial
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agno.exceptions import RunCancelledException
from agno.knowledge._page_knowledge import _PageKnowledge
from agno.knowledge.ingestion import IngestionReport
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.page import PageSyncProgress, SyncReport
from agno.knowledge.page.types import _PageCountGuard
from agno.knowledge.utils import _knowledge_catalog_key
from agno.run import RunContext
from agno.run.cancel import araise_if_cancelled
from agno.run.concurrency import get_worker_ownership
from agno.tools.knowledge.management import _ToolInputError
from agno.utils.log import log_warning, logger
from agno.utils.string import generate_id
from agno.workflow.types import StepProgress


class _Request(BaseModel):
    """A bounded request. Resolve all storage, source and embedding settings on the worker."""

    model_config = ConfigDict(extra="forbid", strict=True)
    knowledge_id: str = Field(min_length=1, max_length=128)
    # An optimistic check only. The worker always resolves the live collection.
    expected_target: Optional[str] = Field(default=None, max_length=36)
    operation: Literal["ingest_url", "ingest_pages", "refresh_content", "refresh_knowledge"]
    url: Optional[str] = Field(default=None, min_length=1, max_length=2048)
    urls: Optional[List[str]] = Field(default=None, min_length=1, max_length=25)
    content_ids: Optional[List[str]] = Field(default=None, min_length=1, max_length=100)
    instructions: Optional[str] = Field(default=None, max_length=2000)
    max_pages: int = Field(default=25, ge=1, le=25)

    @model_validator(mode="after")
    def check_targets(self) -> "_Request":
        for name, operation in (("url", "ingest_url"), ("urls", "ingest_pages"), ("content_ids", "refresh_content")):
            if (getattr(self, name) is not None) != (self.operation == operation):
                raise ValueError("Supply only the targets required by this operation")
        if self.url is not None and not self.url.strip():
            raise ValueError("Supply a public page URL")
        if self.instructions is not None and self.operation != "ingest_url":
            raise ValueError("Instructions require URL selection")
        if len(self.urls or []) > self.max_pages or any(
            not item.strip() or len(item) > 2048 for item in self.urls or self.content_ids or []
        ):
            raise ValueError("Invalid knowledge targets")
        return self


def _database_location(store: Any) -> Optional[tuple]:
    """Identify the configured database without connecting or including credentials."""
    from agno.fs._place import database_place

    engine = getattr(store, "db_engine", None)
    url = getattr(engine, "url", None)
    if url is None or not isinstance(getattr(url, "database", None), str):
        return None
    return database_place(engine) or (url.get_backend_name(), url.host, url.port, url.database)


def _target(kb: Knowledge) -> str:
    # Neither a name-based nor an explicit ID identifies the storage a job
    # was submitted against. A managed site can be renamed without moving it.
    if isinstance(kb, _PageKnowledge):
        from agno.knowledge.page._coordinator import _index_fingerprint

        assert kb.db is not None and kb.page_store is not None and kb.vector_db is not None
        target = [
            type(kb).__name__,
            kb.index_url,
            kb.public_url,
            kb.page_store.namespace,
            kb.db.id,
            _database_location(kb.db),
            _index_fingerprint(kb.vector_db, kb.index_version),
            getattr(kb.db, "db_schema", None),
            kb.db.knowledge_table_name,
            kb.page_store.backend.table.fullname,
            kb.vector_db.table.fullname,
        ]
        return generate_id(json.dumps(target))
    # Ordinary collections may share a catalog while writing different vector
    # indexes. PgVector's default ID includes the table, but omits its schema.
    vector = kb.vector_db
    storage = {
        key: value
        for key in ("id", "schema", "table_name", "collection_name", "index_name", "namespace")
        if isinstance(value := getattr(vector, key, None), str)
    }
    # A LanceDB table name is local to its directory, even with an explicit vector ID.
    uri = getattr(vector, "uri", None)
    if isinstance(uri, (str, Path)):
        storage["uri"] = str(uri)
    return generate_id(
        json.dumps(
            [
                _knowledge_catalog_key(kb),
                _database_location(kb.db),
                getattr(kb.db, "db_schema", None),
                type(vector).__name__,
                _database_location(vector),
                storage,
            ]
        )
    )


def _validate_discovery(discovered: int, published: int, *, force: bool = False) -> None:
    if not discovered:
        raise _ToolInputError(
            f"Refresh would keep no pages (previously {published}). Check the index and redirects to sign-in pages."
        )
    if not force and published and discovered * 2 < published:
        unit = "page" if discovered == 1 else "pages"
        raise _ToolInputError(
            f"Refresh would keep {discovered} {unit}, less than half of {published} published pages. "
            "Check the index and page redirects."
        )


async def _save_progress(db: Any, ctx: RunContext, message: str, data: Any = None) -> None:
    """Update just the live run. A late snapshot must never replace a result or a newer attempt."""
    update = getattr(db, "update_run_if_matches", None)
    if update is None:
        return
    expected: Dict[str, Any] = {"status": "RUNNING"}
    owner = get_worker_ownership(ctx.run_id)
    if owner is not None:
        if hasattr(db, "update_run_in_session"):
            expected["queue_attempt"] = owner.attempt
        else:
            # SQLite keeps the submitted row pending until the worker saves its result.
            expected["status"] = "PENDING"
    try:
        options = dict(
            run_id=ctx.run_id,
            session_id=ctx.session_id,
            user_id=ctx.user_id,
            expected=expected,
            fields={"knowledge_progress": message[:512], "knowledge_counts": data},
        )
        if inspect.iscoroutinefunction(update):
            await update(**options)
        else:
            await asyncio.to_thread(update, **options)
    except Exception as exc:
        log_warning(f"Could not save knowledge progress for {ctx.run_id} ({type(exc).__name__})")


async def _run_operation(
    kb: Knowledge, request: _Request, ctx: RunContext, db: Any, *, force: bool = False, reindex: bool = False
) -> AsyncGenerator[Union[StepProgress, IngestionReport, SyncReport], None]:
    """Sample progress and check cancellation even during a silent fetch or discovery."""
    latest: Optional[StepProgress] = None

    def progress(message: Union[str, PageSyncProgress]) -> None:
        nonlocal latest
        if isinstance(message, str):
            latest = StepProgress(content=message)
        else:
            latest = StepProgress(
                content=f"{message.stage}: {message.processed}/{message.discovered}", data=message.model_dump()
            )

    async def run() -> Union[IngestionReport, SyncReport]:
        if isinstance(kb, _PageKnowledge):
            # Only a full refresh can prune. Exact repairs can tolerate a partial index.
            return await kb.arefresh(
                paths=request.content_ids,
                reindex=reindex,
                validate_discovery=_PageCountGuard(partial(_validate_discovery, force=force))
                if request.content_ids is None
                else None,
                on_progress=progress,
            )
        if request.operation.startswith("ingest"):
            return await kb.aingest(
                url=request.url,
                urls=request.urls,
                max_pages=request.max_pages,
                instructions=request.instructions,
                on_progress=progress,
            )
        return await kb.arefresh(content_ids=request.content_ids, on_progress=progress)

    task = asyncio.create_task(run())
    sent = None
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=0.25)
            await araise_if_cancelled(ctx.run_id)
            if latest is not None and latest is not sent:
                sent = latest
                if not task.done() and sent.content:
                    await _save_progress(db, ctx, sent.content, sent.data)
                yield sent
        try:
            report = await task
        except (RunCancelledException, _ToolInputError):
            raise
        except Exception as exc:
            logger.exception(f"Knowledge operation {request.operation} failed for run {ctx.run_id}")
            raise RuntimeError(f"{request.operation} failed ({type(exc).__name__}). Check the server logs.") from None
        yield report
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
