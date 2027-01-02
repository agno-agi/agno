import re
from typing import Dict, Iterator, List, Sequence, Tuple

MESSAGE_LIMIT_BYTES = 80_000
# A code block cut between two messages closes in the first and reopens in the next
FENCE_CLOSE = "\n```"
FENCE_OPEN = "```\n"
_LIST_MARKER = r"(?:[-+*]|[0-9]{1,9}[.)])[ \t]+"
_QUOTE_PREFIX = r"(?: {0,3}(?:> {0,3})*>[ \t]?)?"
_FENCE_LINE_RE = re.compile(
    rf"^(?P<quotes>{_QUOTE_PREFIX})(?P<indent> *)(?P<list>{_LIST_MARKER})?(`{{3,}}|~{{3,}})([^\r\n]*)(?:\r?\n|$)",
    re.MULTILINE,
)
_INLINE_CODE_RE = re.compile(r"(?<![`\\])(`+)(?!`).*?(?<!`)\1(?!`)", re.DOTALL)
# Inline code, an escape, balanced emphasis at word boundaries (its marker kept out of the body), or a stray marker
_REASONING_EMPHASIS_RE = re.compile(
    rf"{_INLINE_CODE_RE.pattern}|\\."
    r"|(?<![\w\\*_])(?P<marker>\*\*|\*|__|_)(?![\s*_])(?P<body>(?:(?!(?P=marker)).)+?)(?<![\s\\*_])(?P=marker)(?![\w*_])"
    r"|(?P<stray>[_*]|\\$)"
)


def _escape_reasoning(text: str) -> str:
    """Escape stray Markdown markers in a reasoning line, keeping inline code and the model's own emphasis."""

    def replace(match: "re.Match[str]") -> str:
        if match["stray"]:
            return "\\" + match["stray"]
        marker = match["marker"]
        if marker is None:
            return match[0]
        body = _escape_reasoning(match["body"])
        if marker == "__" and re.fullmatch(r"\w+", match["body"]):
            # A bare name between double underscores is a name such as __init__, not bold text
            return f"\\_\\_{body}\\_\\_"
        # Written with `*` so a kept marker never merges with the `_` the whole line is wrapped in
        return "*" * len(marker) + body + "*" * len(marker)

    return _REASONING_EMPHASIS_RE.sub(replace, text)


_NON_PROSE_INLINE_RE = re.compile(
    rf"{_INLINE_CODE_RE.pattern}|^ {{0,3}}(?: {{4}}|\t)(?![ \t]*{_LIST_MARKER})[^\n]*"
    r"|!?\[[^\[\]\n]*\](?:\((?:[^()\n]|\([^()\n]*\))*\)|\[[^\]\n]*\])?"
    r"|\b(?:[a-z][a-z0-9+.-]{0,31}://|www\.|mailto:|[\w.-]{1,253}\.[a-z]{2,}/)[^\s<>]+|<[^<>\s]+>"
    r"|(?<![\w@])[\w.!#$%&'*+/=?^_`{|}~-]{1,64}@[\w-]+(?:\.[\w-]+)+",
    re.IGNORECASE | re.DOTALL | re.MULTILINE,
)
_TABLE_SEPARATOR_RE = re.compile(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?")
_BLOCK_LINE_RE = re.compile(rf" {{0,3}}(?:>|#{{1,6}}(?:[ \t]|$)|{_LIST_MARKER}|\t)| {{4}}")
_SETEXT_LINE_RE = re.compile(r"[=-]+")


def _markdown_blocks(text: str) -> Iterator[Tuple[str, bool]]:
    """Yield prose and fenced blocks in order, keeping the original text."""
    start = 0
    fence = ""
    quote_depth = max_indent = 0
    for match in _FENCE_LINE_RE.finditer(text):
        quotes, indent, list_marker, marker, rest = match.groups()
        if not fence:
            if (len(indent) > 3 and not text[start : match.start()].strip()) or (marker[0] == "`" and "`" in rest):
                continue
            yield text[start : match.start()], False
            start = match.start()
            fence = marker
            quote_depth = quotes.count(">")
            max_indent = 3 + len(indent) + len(list_marker or "")
        elif (
            quotes.count(">") == quote_depth
            and len(indent) <= max_indent
            and marker.startswith(fence)
            and not list_marker
            and not rest.strip()
        ):
            yield text[start : match.end()], True
            start = match.end()
            fence = ""
    yield text[start:], bool(fence)


def fence_open(text: str) -> bool:
    # Only fence lines count: ```code``` is inline code, and a ~~~ block holds its ``` lines as code
    *_, (_, fenced) = _markdown_blocks(text)
    return fenced


def format_markdown(text: str, *, reasoning: bool) -> str:
    """Give prose lines the hard breaks Teams needs, and italicise reasoning lines."""
    chunks = []
    for block, fenced in _markdown_blocks(text):
        if fenced:
            chunks.append(block)
            continue
        lines = block.split("\n")
        code = iter(_INLINE_CODE_RE.finditer(block))
        span = next(code, None)
        table = in_container = blank = False
        offset = 0
        for index, line in enumerate(lines):
            raw = line.removesuffix("\r")
            following = lines[index + 1] if index + 1 < len(lines) else ""
            while span is not None and span.end() <= offset:
                span = next(code, None)
            line_end = offset + len(raw)
            inside_code = span is not None and span.start() < offset
            while span is not None and span.end() <= line_end:
                span = next(code, None)
            continues_code = span is not None and span.start() < line_end
            offset += len(line) + 1
            table = "|" in raw and (table or bool(_TABLE_SEPARATOR_RE.fullmatch(following.strip())))
            if blank and not raw.startswith(("  ", "\t")):
                in_container = False
            blank = not raw.strip()
            if re.match(rf" {{0,3}}(?:>|{_LIST_MARKER})", raw):
                in_container = True
            breaks_before_next = bool(following.strip()) and not _BLOCK_LINE_RE.match(following)
            if (
                blank
                or in_container
                or table
                or continues_code
                or (reasoning and inside_code)
                or _BLOCK_LINE_RE.match(raw)
                or _SETEXT_LINE_RE.fullmatch(raw.strip())
                or _SETEXT_LINE_RE.fullmatch(following.strip())
            ):
                continue
            formatted = raw
            if reasoning:
                formatted = f"_{_escape_reasoning(raw.strip())}_"
            # Teams collapses soft newlines in plain paragraphs
            if breaks_before_next and not formatted.endswith(("  ", "\\")):
                formatted += "  "
            lines[index] = formatted + line[len(raw) :]
        chunks.append("\n".join(lines))
    return "".join(chunks)


def render_mentions(text: str, ids: Dict[str, str]) -> Tuple[str, List[Tuple[int, int, dict]]]:
    """Turn each `@Name` in prose into a Teams `<at>` tag, with the mention entity and position of each tag."""
    names = "|".join(re.escape(name) for name in sorted(ids, key=len, reverse=True))
    pattern = re.compile(rf"(?<![\w@\\])@({names})(?![\w@]|[-.]\w|['’](?![sS]\b)\w)")
    chunks = []
    mentions: List[Tuple[int, int, dict]] = []
    offset = 0
    for block, fenced in _markdown_blocks(text):
        if fenced:
            chunks.append(block)
            offset += len(block)
            continue
        spans = iter(_NON_PROSE_INLINE_RE.finditer(block))
        span = next(spans, None)
        start = 0
        for match in pattern.finditer(block):
            while span is not None and span.end() <= match.start():
                span = next(spans, None)
            if span is not None and span.start() < match.end():
                continue
            name = match[1]
            tag = f"<at>{name}</at>"
            chunks.extend((block[start : match.start()], tag))
            offset += match.start() - start
            mentions.append(
                (
                    offset,
                    offset + len(tag),
                    {"type": "mention", "text": tag, "mentioned": {"id": ids[name], "name": name}},
                )
            )
            offset += len(tag)
            start = match.end()
        chunks.append(block[start:])
        offset += len(block) - start
    return "".join(chunks), mentions


def split_message(
    text: str, limit_bytes: int = MESSAGE_LIMIT_BYTES, *, protected: Sequence[Tuple[int, int]] = ()
) -> List[str]:
    """Cut text into parts of at most `limit_bytes` UTF-16 bytes at line breaks, keeping protected spans whole."""
    parts = []
    spans = iter(protected)
    span = next(spans, None)
    start = 0
    while start < len(text):
        end = start
        size = 0
        while end < len(text):
            char_size = 4 if ord(text[end]) > 0xFFFF else 2
            if size + char_size > limit_bytes:
                break
            size += char_size
            end += 1
        if end == start:
            raise ValueError("limit_bytes is too small for a character")
        if end < len(text):
            newline = text.rfind("\n", start, end)
            if newline >= start:
                end = newline + 1
        while span is not None and span[1] <= end:
            span = next(spans, None)
        # A span longer than a whole part is cut like other text
        if span is not None and start < span[0] < end:
            end = span[0]
        parts.append(text[start:end])
        start = end
    return parts


# Metadata lines from ReasoningTools that aren't useful to end users
_REASONING_SKIP_PREFIXES = ("Action:", "Next Action:", "Confidence:")


def format_reasoning(text: str) -> str:
    """Drop the reasoning lines that are metadata, keeping code as written."""
    lines = []
    for block, fenced in _markdown_blocks(text):
        if fenced:
            lines.append(block)
            continue
        for line in block.splitlines(keepends=True):
            stripped = line.strip()
            if line.startswith(("    ", "\t")) or (
                stripped not in ("—", "---") and not stripped.startswith(_REASONING_SKIP_PREFIXES)
            ):
                lines.append(line)
    return "".join(lines)
