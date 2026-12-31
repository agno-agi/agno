"""Lossless tool result references for Agno trace storage."""

from __future__ import annotations

import json
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from hashlib import sha256
from threading import Lock
from typing import TYPE_CHECKING, Any, Dict, List, Sequence, Tuple, Union

from agno.utils.log import log_warning
from agno.utils.string import POSTGRES_INVALID_CHARS_REGEX

if TYPE_CHECKING:
    from agno.tracing.schemas import Span

# OTel attributes cannot be dictionaries. Keep the versioned storage metadata
# separate from user message content so a prompt cannot manufacture a reference.
_REFS = "agno.storage.tool_refs.v1"
_KIND = "openinference.span.kind"
_MIN_LENGTH = 1024


@dataclass
class _Prefix:
    raw: str
    compact: str
    count: int
    matches: Dict[int, Tuple[str, str]]


@dataclass
class _Pending:
    ids: Dict[Tuple[str, bytes], str] = field(default_factory=dict)
    prefixes: Dict[str, _Prefix] = field(default_factory=dict)
    finished: set[str] = field(default_factory=set)


class ToolResultIndex:
    """Bounded per-exporter index. Eviction only affects compression, never reads."""

    def __init__(self) -> None:
        self._ids: OrderedDict[Tuple[str, bytes], str] = OrderedDict()
        self._prefixes: OrderedDict[str, _Prefix] = OrderedDict()
        self._lock = Lock()

    def _partition(self, spans: List[Span]) -> Tuple[List[Span], List[Span]]:
        # Non-transactional stores may partially commit or silently drop writes.
        # Write eligible sources first, then verify them before creating references.
        tools: List[Span] = []
        remaining: List[Span] = []
        for span in spans:
            output = span.attributes.get("output.value")
            if span.attributes.get(_KIND) == "TOOL" and isinstance(output, str) and len(output) >= _MIN_LENGTH:
                tools.append(span)
            else:
                remaining.append(span)
        return tools, remaining

    def write(self, db: Any, spans: List[Span]) -> None:
        tools, remaining = self._partition(spans)
        if tools and db._insert_span_batch(tools):
            self.committed(self.prepare(tools)[1])
        if remaining:
            stored, pending = self.prepare(remaining)
            if db._insert_span_batch(stored):
                self.committed(pending)

    async def awrite(self, db: Any, spans: List[Span]) -> None:
        tools, remaining = self._partition(spans)
        if tools and await db._insert_span_batch(tools):
            self.committed(self.prepare(tools)[1])
        if remaining:
            stored, pending = self.prepare(remaining)
            if await db._insert_span_batch(stored):
                self.committed(pending)

    def prepare(self, spans: List[Span]) -> Tuple[List[Span], _Pending]:
        pending = _Pending()
        for span in spans:
            if span.parent_span_id is None:
                pending.finished.add(span.trace_id)
            output = span.attributes.get("output.value")
            if span.attributes.get(_KIND) == "TOOL" and isinstance(output, str) and len(output) >= _MIN_LENGTH:
                # Postgres sanitizes the stored tool text. Never reference a changed value.
                if not POSTGRES_INVALID_CHARS_REGEX.search(output):
                    pending.ids[span.trace_id, sha256(output.encode(errors="surrogatepass")).digest()] = span.span_id

        stored = []
        for span in spans:
            raw = span.attributes.get("input.value")
            if (
                span.attributes.get(_KIND) == "LLM"
                and _REFS not in span.attributes
                and isinstance(raw, str)
                and len(raw) >= _MIN_LENGTH
                and '"tool"' in raw
            ):
                try:
                    span = self._compact(span, raw, pending)
                except (ValueError, RecursionError):
                    # Non-standard inputs must still be stored verbatim.
                    pass
            stored.append(span)
        return stored, pending

    def _compact(self, span: Span, raw: str, pending: _Pending) -> Span:
        trace_id = span.trace_id
        with self._lock:
            if not pending.ids and not self._ids:
                return span
            prefix = pending.prefixes.get(trace_id) or self._prefixes.get(trace_id)

        # OpenInference appends messages to {"messages": [...]}. Reuse only
        # complete, byte-for-byte matching messages with the same JSON escaping.
        header = '{"messages": ['
        offset = 0
        matches: Dict[int, Tuple[str, str]] = {}
        compact_prefix = ""
        fragment = raw
        if (
            prefix
            and raw.isascii() == prefix.raw.isascii()
            and raw.startswith(prefix.raw)
            and raw.startswith(", ", len(prefix.raw))
        ):
            fragment = header + raw[len(prefix.raw) + 2 :]
            compact_prefix = prefix.compact + ", "
            offset = prefix.count
            matches = prefix.matches.copy()

        data = json.loads(fragment)
        messages = data.get("messages") if isinstance(data, dict) else None
        if not isinstance(messages, list) or not messages:
            return span
        ascii_only = raw.isascii()
        for i, message in enumerate(messages, offset):
            if not isinstance(message, dict) or message.get("role") != "tool":
                continue
            content = message.get("content")
            if not isinstance(content, str) or len(content) < _MIN_LENGTH:
                continue
            key = (trace_id, sha256(content.encode(errors="surrogatepass")).digest())
            with self._lock:
                source = pending.ids.get(key) or self._ids.get(key)
            if source:
                matches[i] = (source, content)
        if not matches or json.dumps(data, ensure_ascii=ascii_only) != fragment:
            return span

        attrs = span.attributes.copy()
        refs: Dict[str, Any] = {"ascii": ascii_only}
        for i, (source, content) in matches.items():
            if i >= offset:
                messages[i - offset]["content"] = None
            # A provider can independently redact or drop flattened attributes.
            flat = f"llm.input_messages.{i}.message.content"
            flattened = attrs.get(flat) == content
            if flattened:
                del attrs[flat]
            refs[str(i)] = [source, flattened]
        compact = json.dumps(data, ensure_ascii=ascii_only)
        if offset:
            compact = compact_prefix + compact[len(header) :]
        attrs[_REFS] = refs
        attrs["input.value"] = compact
        # Bound retained text and release it when the trace root arrives.
        if len(raw) <= 256 * 1024 and len(data) == 1 and raw.startswith(header) and raw.endswith("]}"):
            pending.prefixes[trace_id] = _Prefix(raw[:-2], compact[:-2], offset + len(messages), matches)
        return replace(span, attributes=attrs)

    def committed(self, pending: _Pending) -> None:
        # Publish references only after a write acknowledgement or transaction commit.
        with self._lock:
            self._ids.update(pending.ids)
            while len(self._ids) > 4096:
                self._ids.popitem(last=False)
            self._prefixes.update(pending.prefixes)
            for trace_id in pending.finished:
                self._prefixes.pop(trace_id, None)
            while len(self._prefixes) > 16:
                self._prefixes.popitem(last=False)


@dataclass
class _Root:
    trace_id: str
    span_id: str
    attributes: Dict[str, Any]


def _references(
    spans: Sequence[Union[Span, _Root]],
) -> Tuple[List[Union[Span, _Root]], Dict[Tuple[str, str], Dict[str, Any]], List[str]]:
    compact = [span for span in spans if span.attributes and isinstance(span.attributes.get(_REFS), dict)]
    if not compact:
        return [], {}, []

    sources = {(s.trace_id, s.span_id): s.attributes for s in spans}
    missing = set()
    for span in compact:
        for index, ref in span.attributes[_REFS].items():
            if index.isdecimal() and isinstance(ref, list) and len(ref) == 2 and isinstance(ref[0], str):
                if (span.trace_id, ref[0]) not in sources:
                    missing.add(ref[0])
    return compact, sources, list(missing)


def _restore(compact: Sequence[Union[Span, _Root]], sources: Dict[Tuple[str, str], Dict[str, Any]]) -> None:
    for span in compact:
        attrs = span.attributes
        refs = attrs.pop(_REFS)
        try:
            data = json.loads(attrs["input.value"])
            for index, ref in refs.items():
                if not index.isdecimal():
                    continue
                source, flattened = ref
                tool = sources.get((span.trace_id, source), {})
                content = tool.get("output.value")
                if tool.get(_KIND) != "TOOL" or not isinstance(content, str):
                    log_warning(f"Missing tool result for span {span.span_id}")
                    continue
                data["messages"][int(index)]["content"] = content
                if flattened:
                    attrs[f"llm.input_messages.{index}.message.content"] = content
            attrs["input.value"] = json.dumps(data, ensure_ascii=refs["ascii"])
        except (KeyError, IndexError, TypeError, ValueError, RecursionError):
            log_warning(f"Invalid tool references for span {span.span_id}")


def _attributes(row: Dict[str, Any]) -> Dict[str, Any]:
    attrs = row.get("attributes") or {}
    return json.loads(attrs) if isinstance(attrs, str) else attrs


def restore_spans(db: Any, spans: List[Span]) -> List[Span]:
    """Reuse sources on the current page and fetch omitted tools in bulk."""
    compact, sources, missing = _references(spans)
    if missing:
        for row in db._span_rows(missing):
            sources[row["trace_id"], row["span_id"]] = _attributes(row)
    _restore(compact, sources)
    return spans


async def arestore_spans(db: Any, spans: List[Span]) -> List[Span]:
    compact, sources, missing = _references(spans)
    if missing:
        for row in await db._span_rows(missing):
            sources[row["trace_id"], row["span_id"]] = _attributes(row)
    _restore(compact, sources)
    return spans


async def trace_inputs(db: Any, trace_ids: List[str]) -> Dict[str, Any]:
    """Read root inputs for a summary page without hydrating child spans."""
    from agno.db.base import AsyncBaseDb

    if not trace_ids:
        return {}
    is_async = isinstance(db, AsyncBaseDb)
    if hasattr(type(db), "_trace_inputs"):
        return await db._trace_inputs(trace_ids) if is_async else db._trace_inputs(trace_ids)

    inputs: Dict[str, Any] = {}
    if hasattr(type(db), "_span_rows"):
        rows = db._span_rows(trace_ids, roots=True)
        if is_async:
            rows = await rows
        roots = [_Root(row["trace_id"], row["span_id"], _attributes(row)) for row in rows]
        compact, sources, missing = _references(roots)
        if missing:
            tools = db._span_rows(missing)
            if is_async:
                tools = await tools
            for row in tools:
                sources[row["trace_id"], row["span_id"]] = _attributes(row)
        _restore(compact, sources)
        for item in roots:
            inputs.setdefault(item.trace_id, item.attributes.get("input.value"))
        return inputs

    # Preserve the existing contract for third-party database adapters.
    for trace_id in trace_ids:
        spans = await db.get_spans(trace_id=trace_id) if is_async else db.get_spans(trace_id=trace_id)
        root = next((s for s in spans if not s.parent_span_id), None)
        if root and hasattr(root, "attributes"):
            inputs[trace_id] = root.attributes.get("input.value")
    return inputs
