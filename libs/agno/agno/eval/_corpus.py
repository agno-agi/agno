"""Optional checks against a published page snapshot or an application lookup."""

from __future__ import annotations

import asyncio
import inspect
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Sequence

if TYPE_CHECKING:
    from agno.eval.search import SearchCase


# Shared only by the ordered searches of one aggregate run. Page bodies
# still have to satisfy each dataset's own validation and character budget.
_catalogs: ContextVar[dict[int, Any] | None] = ContextVar("eval_catalogs", default=None)


async def validate_corpus(cases: Sequence[SearchCase], source: Any, max_chars: int) -> str | None:
    paths = dict.fromkeys(key for case in cases for key in case.expected)
    states: dict[Any, bool | None] = {}
    revision = None
    if callable(source):
        for key in paths:
            state = source(key) if inspect.iscoroutinefunction(source) else await asyncio.to_thread(source, key)
            state = await state if inspect.isawaitable(state) else state
            if state is not None and not isinstance(state, bool):
                raise ValueError("corpus lookup must return True (retrievable), False (empty), or None (missing)")
            states[key] = state
    elif getattr(source, "page_store", None) is not None:
        from agno.knowledge.chunking.page import PageMarkdownChunking
        from agno.knowledge.page import to_page_path

        catalogs = _catalogs.get()
        if catalogs is not None and id(source) in catalogs:
            catalog = catalogs[id(source)]
        else:
            await source.asetup()
            catalog = await source.filesystem.aget_corpus()
            if catalogs is not None:
                catalogs[id(source)] = catalog
        revision = catalog.stamp
        chunker = PageMarkdownChunking()
        remaining = max_chars
        for key in paths:
            if not isinstance(key, str):
                raise ValueError("page identifiers must be site paths")
            path = to_page_path(key)
            page = catalog.pages.get(path)
            if page is None:
                states[key] = None
                continue
            body = await source.aread_full_page(path, revision=page.revision, max_chars=remaining)
            if body is None or len(body) > remaining:
                raise ValueError(f"corpus character limit exceeded at {key}")
            remaining -= len(body)
            states[key] = bool(chunker.chunk_texts(body))
    else:
        for key in paths:
            content = await source.aget_content_by_id(key)
            status = getattr(content, "status", None)
            if status in ("failed", "processing"):
                raise ValueError(f"invalid corpus: {key} is {status}")
            # Partial ingestion still has searchable chunks. Older records may lack a status.
            states[key] = None if content is None else getattr(content, "size", None) != 0

    problems = []
    for case in cases:
        missing = [key for key in case.expected if states[key] is None]
        if missing:
            problems.append(f"{case.query}: missing {missing}")
        elif case.expect_empty == any(states[key] for key in case.expected):
            problems.append(f"{case.query}: " + ("gained content" if case.expect_empty else "no retrievable content"))
    if problems:
        raise ValueError("invalid corpus: " + "; ".join(problems))
    return revision
