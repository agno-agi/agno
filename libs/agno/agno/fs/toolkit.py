"""FileSystemTools: the tool surface over FileSystem, built by ``FileSystem.tools()``.

To the agent this is just a filesystem: six tools share their names, shapes and
output formats with ``agno.tools.workspace.Workspace`` (``read_file``,
``write_file``, ``list_files``, ``search_content``, ``move_file``,
``delete_file``), plus three additions the durability use cases need:
``append_file`` (line-oriented, with an optional per-line dedupe),
``replace_lines`` (edit a line range without rewriting the file) and
``check_lines`` (batch exact-line membership, the dedupe primitive).

``list_files`` and ``search_content`` return a little more than their Workspace
counterparts: a file's last-modified time, and the line number and total count of
each search hit. Both are what an agent needs to orient in state it wrote days
ago, and neither changes a signature, so Workspace parity holds where it is
tested.

These names deliberately collide with the rest of the file-toolkit family
(Workspace, FileTools, PythonTools, CodingTools, ...). Agno's tool resolver
keeps the first registration per name and drops later duplicates with a logged
warning. Use ``Agent(filesystem=[...])`` for multiple filesystem stores: the
agent qualifies each store's tool names to avoid collisions. Manually attached
toolkits still need distinct tool names.
"""

import asyncio
import json
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime, timezone
from fnmatch import fnmatch
from typing import Any, Dict, List, Optional, Union
from weakref import WeakKeyDictionary

# Real module-level imports, never TYPE_CHECKING-only: with postponed annotations a
# deferred import does not fail loudly. get_type_hints raises during schema
# building, the warning is downgraded, and the tool ships an empty JSON schema.
from agno.agent.agent import Agent
from agno.fs._paths import build_chunk, normalize_directory, path_sort_key
from agno.fs.errors import InvalidPathError, QuotaExceededError
from agno.fs.fs import FileSystem
from agno.run import RunContext
from agno.team.team import Team
from agno.tools.toolkit import Toolkit
from agno.utils.log import log_debug, log_error, log_warning

_MAX_DIR_ENTRIES = 200

_MAX_READ_CHARS = 100_000
"""Cap on a whole-file read, in characters.

A context budget, deliberately not ``max_file_bytes``: that is a storage cap in
bytes, an order of magnitude larger, and comparing it against a character count
made this guard unreachable (UTF-8 gives chars <= bytes, so a file the store
accepted always passed).
"""


def _format_size(size: float) -> str:
    """Format a file size in bytes to a human-readable string."""
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{int(size)}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}GB"


def _format_time(updated_at: Optional[int]) -> Optional[str]:
    """Epoch seconds as ISO 8601 UTC, or None on a backend that does not track it."""
    if updated_at is None:
        return None
    return datetime.fromtimestamp(updated_at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _line_count(contents: str) -> int:
    """Number of real lines, ignoring the empty element a terminal newline produces."""
    lines = contents.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    return len(lines)


def _format_with_line_numbers(text: str, start_line: int = 1) -> str:
    """Prefix each line with its 1-indexed number, ``cat -n`` style.

    The numbers reflect the actual line in the source file: when reading a chunk
    starting at line 50, the first returned line is numbered 50.
    """
    lines = text.split("\n")
    # Drop the trailing empty element produced by a terminal newline.
    if lines and lines[-1] == "":
        lines = lines[:-1]
    return "\n".join(f"{i + start_line:6d}\t{line}" for i, line in enumerate(lines))


class FileSystemTools(Toolkit):
    """Toolkit over one ``FileSystem`` file store. Build it with ``FileSystem.tools()``.

    Registers the notes seven by default (``allow_delete=True`` adds
    ``delete_file``; ``include_tools`` selects explicitly from the whole
    nine-tool surface), or the three read tools when ``read_only=True`` (the surface for a consumer agent that consults another
    agent's namespace by shared name). Holds the matching FileSystem instructions,
    led by the store's ``description`` when it has one,
    which reach the system prompt only under ``add_instructions=True``; otherwise
    compose this toolkit's ``instructions`` attribute into the agent's own
    instructions, and the whole system prompt stays the developer's
    (``FileSystem.instructions()`` is the usage text alone, with no description). Tool errors are returned as
    ``"Error: ..."`` strings, never raised. Writes are last-writer-wins by
    design. They operate within the configured filesystem and need no confirmation
    by default (pass ``requires_confirmation_tools`` to opt in).

    The six shared tool names (``read_file``, ``write_file``, ``list_files``,
    ``search_content``, ``move_file``, ``delete_file``) deliberately collide with
    the rest of the file-toolkit family (Workspace, FileTools, PythonTools, ...).
    Agno's resolver keeps the first registration per name and drops later duplicates
    with a logged warning. Pass multiple stores through ``Agent(filesystem=[...])``
    to give each store distinct tool names.
    """

    # The whole surface, exported for callers that want everything explicitly.
    FULL_TOOLS: List[str] = [
        "read_file",
        "write_file",
        "append_file",
        "replace_lines",
        "list_files",
        "search_content",
        "check_lines",
        "move_file",
        "delete_file",
    ]
    # The default surface: the notes seven. check_lines (the batched record-set
    # membership test) is requested by name via include_tools; delete_file (the
    # one tool that can lose work) sits behind allow_delete=True.
    DEFAULT_TOOLS: List[str] = [
        "read_file",
        "write_file",
        "append_file",
        "replace_lines",
        "list_files",
        "search_content",
        "move_file",
    ]
    READ_ONLY_TOOLS: List[str] = ["read_file", "list_files", "search_content"]
    # What a read-only toolkit may select from via include_tools.
    _READ_CAPABLE_TOOLS: List[str] = ["read_file", "list_files", "search_content", "check_lines"]

    def __init__(
        self,
        fs: FileSystem,
        read_only: bool = False,
        allow_delete: bool = False,
        instructions: Optional[str] = None,
        add_instructions: bool = False,
        **kwargs,
    ):
        self.fs = fs
        self.read_only = read_only
        self.allow_delete = allow_delete
        # Every mutating tool is a read-modify-write over one row, and a model's
        # tool calls for one turn are gathered concurrently (models/base.py) -
        # the path AgentOS REST and /mcp take. Two replace_lines on one note
        # both read the pre-edit content and the second write wins, with both
        # tool results reporting success. Same guard entity memory takes for
        # its rows, and the same honesty: single process only.
        # The locks are kept on the FileSystem, so every toolkit made from one FileSystem object
        # shares them: an agent's toolkit and Super Agent's notes toolkit edit one note in turn.
        locks = getattr(fs, "_write_locks", None)
        self._write_locks: Any = locks if locks is not None else WeakKeyDictionary()
        if read_only and allow_delete:
            raise ValueError("allow_delete=True contradicts read_only=True; pick one.")
        if instructions is None:
            instructions = FileSystem.instructions(read_only=read_only)
            if fs.user_scoped is False and fs.user_id is None and "user_id" not in fs._placeholders:
                instructions += (
                    "\nPeople with access to this filesystem share its files. A file's presence or edit time "
                    "doesn't tell you who wrote it. For 'my note', use a title or path from this person's "
                    "messages or memory. If neither identifies a file, ask for its title. Even if you have "
                    "already read a file, leave its contents out of your reply until they identify it. Answer 'what do you remember about me?' from the person's own memory."
                )
        if fs.description:
            # The default text is the same for every store, so the description leads.
            instructions = f"{self.description_line}\n{instructions}"

        if kwargs.get("include_tools") is not None:
            # include_tools is a fully explicit whitelist over the whole
            # (read-capable) surface: naming check_lines or delete_file there IS
            # the opt-in for them.
            registered = self._READ_CAPABLE_TOOLS if read_only else self.FULL_TOOLS
        elif read_only:
            registered = self.READ_ONLY_TOOLS
        else:
            registered = self.DEFAULT_TOOLS + (["delete_file"] if allow_delete else [])
        if kwargs.get("exclude_tools"):
            # Excluding a tool that exists but is not in this set (delete_file,
            # which left the default) is a no-op, not an error - upgraders used
            # exclude_tools=["delete_file"] as the safety idiom. A name that is
            # no tool at all is still a typo, and swallowing it silently leaves
            # a tool registered that the caller believed was gone - say so
            # without breaking a call that otherwise resolves fine.
            unknown = [name for name in kwargs["exclude_tools"] if name not in self.FULL_TOOLS]
            if unknown:
                log_warning(
                    f"FileSystem.tools: exclude_tools names {unknown}, which are not FileSystem "
                    f"tools - check the spelling, because nothing was excluded for them. "
                    f"Available: {', '.join(self.FULL_TOOLS)}."
                )
            kwargs["exclude_tools"] = [name for name in kwargs["exclude_tools"] if name in registered]
        sync_tools = [getattr(self, name) for name in registered]
        async_tools = [(getattr(self, "a" + name), name) for name in registered]

        super().__init__(
            # A registry resolves a persisted tool by its toolkit name, so two file
            # toolkits in one registry need distinct names to rebind correctly.
            name=kwargs.pop("name", "filesystem"),
            tools=sync_tools,
            async_tools=async_tools,
            instructions=instructions,
            add_instructions=add_instructions,
            **kwargs,
        )

    @property
    def description_line(self) -> str:
        """The store's description as the model reads it, or an empty string."""
        return f"Description: {self.fs.description}" if self.fs.description else ""

    @property
    def can_write(self) -> bool:
        """Whether any registered tool can change files, after include/exclude_tools."""
        read_capable = set(self._READ_CAPABLE_TOOLS)
        return any(name not in read_capable for name in self.functions)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _resolved(
        self,
        run_context: Optional[RunContext],
        agent: Optional[Agent],
        team: Optional[Team],
    ) -> FileSystem:
        """Resolve a templated namespace from injected context. Fails closed."""
        return self.fs._resolve_from_context(run_context=run_context, agent=agent, team=team)

    @staticmethod
    def _quota_error(e: QuotaExceededError, path: str) -> str:
        if e.scope == "file":
            return (
                f"Error: {path} would be {e.current} bytes (limit {e.limit} per file). "
                "Split the topic into smaller files (or partition by date) and retry."
            )
        return (
            f"Error: storage is full ({e.current} of {e.limit} bytes). "
            "Free space only if you have a tool for it and only from files you are certain are "
            "obsolete (see list_files). Never overwrite or discard records you might still need "
            "to make room; if nothing is safely disposable, stop and report that storage is full."
        )

    # ------------------------------------------------------------------
    # Read tools
    # ------------------------------------------------------------------

    def read_file(
        self,
        path: str,
        start_line: Optional[int] = None,
        end_line: Optional[int] = None,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Read a file in this filesystem and return its contents with line numbers.

        Each line is prefixed with its 1-indexed line number. Line numbers reflect the
        actual line in the file, so reading lines 50-60 numbers the first line 50. The
        numbers are display only: never include them in content you pass to write_file,
        append_file or replace_lines.

        :param path: File path, e.g. "notes/decisions.md".
        :param start_line: Optional 1-indexed first line to return.
        :param end_line: Optional 1-indexed last line to return (inclusive).
        :return: Line-numbered contents, or an error message starting with "Error".
        """
        try:
            log_debug(f"read_file: {path}")
            fs = self._resolved(run_context, agent, team)
            contents = fs.read(path)
            if contents is None:
                return f"Error: file not found: {path}"
            total = _line_count(contents)
            if total == 0:
                return f"({path} is empty)"
            if start_line is None and end_line is None:
                if len(contents) > _MAX_READ_CHARS:
                    return (
                        f"Error: file too long to read whole ({len(contents)} chars, {total} lines; "
                        f"limit {_MAX_READ_CHARS} chars). Read a range with start_line/end_line, or "
                        "use search_content first: it reports each matching file's first-match line."
                    )
                return _format_with_line_numbers(contents, start_line=1)
            start = start_line if start_line is not None else 1
            end = end_line if end_line is not None else total
            # Report a bad range instead of returning an empty string. An empty result
            # is indistinguishable from an empty file and gives the caller nothing to
            # correct, so every out-of-range case names the file's real line count.
            if start < 1:
                return f"Error: start_line must be 1 or greater (got {start})."
            if end < 1:
                return f"Error: end_line must be 1 or greater (got {end})."
            # Past-EOF before inverted-range: when end_line is omitted it defaults to
            # the line count, so a start past the end would otherwise be reported as
            # an end_line problem for a parameter the caller never passed.
            if start > total:
                return f"Error: start_line {start} is past the end of {path}, which has {total} lines."
            if end < start:
                return f"Error: end_line {end} is before start_line {start}."
            lines = contents.split("\n")
            chunk = "\n".join(lines[start - 1 : min(end, total)])
            return _format_with_line_numbers(chunk, start_line=start)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"read_file failed: {e}")
            return f"Error: {e}"

    def list_files(
        self,
        directory: str = ".",
        pattern: Optional[str] = None,
        recursive: bool = False,
        max_depth: int = 3,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """List files in this filesystem.

        Entries are ``{"path", "type", "size", "updated"}``, where ``type`` is "file" or
        "dir", ``size`` is human-readable for files and null for dirs, and ``updated``
        is when the file last changed (UTC). The entries have no author field.
        The result also reports total usage against the storage limit.

        :param directory: Directory to list (default "." = top level), e.g. "seen".
        :param pattern: Optional glob to filter names, e.g. "*.md".
        :param recursive: If True, walk the directory tree up to ``max_depth`` levels deep.
        :param max_depth: Depth limit when ``recursive=True`` (default 3).
        :return: JSON with keys ``directory``, ``pattern``, ``recursive``, ``files``, ``usage``.
        """
        try:
            fs = self._resolved(run_context, agent, team)
            metas = fs.list(directory)
            normalized_directory = normalize_directory(directory)
            prefix_len = 0 if not normalized_directory else len(normalized_directory.split("/"))
            # Entries appear down to max_depth levels of nesting below `directory`;
            # the boundary directory is itself enumerated, so paths carry up to
            # max_depth + 1 segments below it.
            depth_cap = max_depth + 1 if recursive else 1

            file_entries: List[Dict[str, Union[str, None]]] = []
            dir_paths: set = set()
            for meta in metas:
                segments = meta.path.split("/")
                rel = segments[prefix_len:]
                if len(rel) <= depth_cap:
                    # An empty pattern means no filter: Workspace truthiness, not `is None`
                    # (models do pass pattern="").
                    if not pattern or fnmatch(segments[-1], pattern):
                        file_entries.append(
                            {
                                "path": meta.path,
                                "type": "file",
                                "size": _format_size(meta.size_bytes),
                                "updated": _format_time(meta.updated_at),
                            }
                        )
                for k in range(1, min(len(rel) - 1, depth_cap) + 1):
                    dir_path = "/".join(segments[: prefix_len + k])
                    if not pattern or fnmatch(dir_path.split("/")[-1], pattern):
                        dir_paths.add(dir_path)

            sorted_dirs = sorted(dir_paths, key=path_sort_key)
            truncated_dirs = 0
            if len(sorted_dirs) > _MAX_DIR_ENTRIES:
                truncated_dirs = len(sorted_dirs) - _MAX_DIR_ENTRIES
                sorted_dirs = sorted_dirs[:_MAX_DIR_ENTRIES]
            dir_entries: List[Dict[str, Union[str, None]]] = [
                {"path": dir_path, "type": "dir", "size": None, "updated": None} for dir_path in sorted_dirs
            ]

            # Cap files as well as dirs. The namespace quota bounds total BYTES, not
            # entry count, so a namespace of many tiny files would otherwise dump an
            # unbounded listing straight into the model's context.
            file_entries.sort(key=lambda e: path_sort_key(str(e["path"])))
            truncated_files = 0
            if len(file_entries) > _MAX_DIR_ENTRIES:
                truncated_files = len(file_entries) - _MAX_DIR_ENTRIES
                file_entries = file_entries[:_MAX_DIR_ENTRIES]

            entries = sorted(file_entries + dir_entries, key=lambda e: path_sort_key(str(e["path"])))
            if truncated_files:
                entries.append(
                    {"path": f"...and {truncated_files} more", "type": "file", "size": None, "updated": None}
                )
            if truncated_dirs:
                entries.append({"path": f"...and {truncated_dirs} more", "type": "dir", "size": None, "updated": None})

            current_usage = fs.usage()
            return json.dumps(
                {
                    "directory": directory,
                    "pattern": pattern,
                    "recursive": recursive,
                    "files": entries,
                    "usage": {
                        "files": current_usage.file_count,
                        "bytes_used": current_usage.total_bytes,
                        "bytes_limit": fs.max_namespace_bytes,
                    },
                },
                indent=2,
            )
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"list_files failed: {e}")
            return f"Error: {e}"

    def search_content(
        self,
        query: str,
        directory: str = ".",
        limit: int = 10,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Search files in this filesystem for text (case-insensitive substring match).

        Each result gives the line number of the first match, so you can follow up with
        read_file(path, start_line=..., end_line=...) instead of reading the whole file.
        ``matches`` counts every occurrence in that file, while ``snippet`` shows only
        the first.

        :param query: Substring to search for.
        :param directory: Directory to scope the search (default "." = everything).
        :param limit: Maximum matching files to return (default 10).
        :return: JSON with keys ``query``, ``matches_found``, ``files`` (each
            ``{"file", "line", "matches", "size", "snippet"}``).
        """
        try:
            if not query or not query.strip():
                return "Error: query cannot be empty"
            fs = self._resolved(run_context, agent, team)
            matches = fs.search(query, directory=directory, limit=limit)
            files = [
                {
                    "file": match.path,
                    "line": match.line,
                    "matches": match.match_count,
                    "size": _format_size(match.size_bytes),
                    "snippet": match.snippet,
                }
                for match in matches
            ]
            return json.dumps({"query": query, "matches_found": len(files), "files": files}, indent=2)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"search_content failed: {e}")
            return f"Error: {e}"

    def check_lines(
        self,
        lines: List[str],
        directory: str = ".",
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Check which of these exact lines already exist in this filesystem.

        Exact whole-line matching: a line counts as found only if some file contains
        it as a complete line. Use this before acting on items so you never repeat
        work, then record the new ones with append_file (one per line).

        :param lines: The records to check, e.g. a list of URLs or IDs. Max 200. Pass
            each record in exactly the form you will store it. Matching is literal,
            so "example.com/a" and "https://example.com/a/" are different records.
        :param directory: Directory to scope the check (default "." = everything),
            e.g. "seen".
        :return: JSON: {"found": [...], "missing": [...]}.
        """
        try:
            fs = self._resolved(run_context, agent, team)
            result = fs.contains(lines, directory=directory)
            return json.dumps({"found": result.found, "missing": result.missing}, indent=2)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"check_lines failed: {e}")
            return f"Error: {e}"

    # ------------------------------------------------------------------
    # Write tools
    # ------------------------------------------------------------------

    def write_file(
        self,
        path: str,
        content: str,
        overwrite: bool = True,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Create or overwrite a file. For adding records to a log-style file, use
        append_file instead, since it cannot clobber existing lines.

        :param path: File path, e.g. "state/last-run.md". Parent folders are implicit.
        :param content: The complete new file content.
        :param overwrite: If False, fail when the file already exists (default True).
        :return: Success message with the byte count, or an error message.
        """
        try:
            fs = self._resolved(run_context, agent, team)
            meta = fs.write(path, content, overwrite=overwrite)
            return f"Wrote {meta.size_bytes} bytes to {path}"
        except FileExistsError:
            if not overwrite:
                return f"Error: file exists and overwrite=False: {path}"
            # overwrite=True yet a FileExistsError surfaced: a path segment collides with
            # an existing file on disk. Blaming overwrite here is false and makes the
            # model retry identically.
            return f"Error: cannot write {path}: a parent path segment is an existing file."
        except QuotaExceededError as e:
            return self._quota_error(e, path)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"write_file failed: {e}")
            return f"Error: {e}"

    def append_file(
        self,
        path: str,
        content: str,
        unique: bool = False,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Append lines to a file, creating it if needed.

        Line-oriented: appended content always starts on a fresh line and ends with a
        newline. Keep one record per line (one URL, one ID) so exact-line checks can match
        records exactly.

        :param path: File path, e.g. "seen/2026-07-24.md". Parent folders are implicit.
        :param content: One or more lines to append.
        :param unique: If True, skip lines the file already contains, so a record log
            cannot gain a duplicate. Use it when appending records.
        :return: Success message with the file's new size, or an error message.
        """
        try:
            fs = self._resolved(run_context, agent, team)
            if unique:
                # Size delta rather than a second copy of the filter: whatever the
                # dedupe kept is exactly what the file grew by.
                previous = fs.read(path)
                before_bytes = len(previous.encode("utf-8")) if previous else 0
                meta = fs.append(path, content, unique=True)
                added = meta.size_bytes - before_bytes
                if added <= 0:
                    return f"Appended nothing to {path}: every line was already present (still {meta.size_bytes} bytes)"
                return f"Appended {added} bytes to {path}, skipping lines already present (now {meta.size_bytes} bytes)"
            meta = fs.append(path, content)
            chunk = build_chunk(content)
            appended_bytes = len(chunk.encode("utf-8")) if chunk else 0
            return f"Appended {appended_bytes} bytes to {path} (now {meta.size_bytes} bytes)"
        except QuotaExceededError as e:
            return self._quota_error(e, path)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"append_file failed: {e}")
            return f"Error: {e}"

    def replace_lines(
        self,
        path: str,
        start_line: int,
        end_line: int,
        content: str = "",
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Replace lines start_line through end_line with new content, or delete them.

        Use this to correct part of a file instead of rewriting the whole thing with
        write_file. Read the file (or search it) first to get the line numbers, which
        are 1-indexed and inclusive on both ends. Leave content empty to delete the
        range. Pass only the text itself: never the line-number prefixes read_file
        displays.

        :param path: File path, e.g. "notes/decisions.md".
        :param start_line: First line to replace, 1-indexed.
        :param end_line: Last line to replace, inclusive.
        :param content: Replacement lines. Empty deletes the range.
        :return: Success message with the file's new size, or an error message.
        """
        try:
            fs = self._resolved(run_context, agent, team)
            meta = fs.replace_lines(path, start_line, end_line, content)
            action = "Deleted" if not content else "Replaced"
            return f"{action} lines {start_line}-{end_line} in {path} (now {meta.size_bytes} bytes)"
        except FileNotFoundError:
            return f"Error: file not found: {path}"
        except ValueError as e:
            return f"Error: {e}"
        except QuotaExceededError as e:
            return self._quota_error(e, path)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"replace_lines failed: {e}")
            return f"Error: {e}"

    def move_file(
        self,
        src: str,
        dst: str,
        overwrite: bool = False,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Move or rename a file.

        :param src: Source file path.
        :param dst: Destination path. Parent folders are implicit.
        :param overwrite: If True, replace dst if it exists (default False).
        :return: Success message, or an error message.
        """
        try:
            fs = self._resolved(run_context, agent, team)
            fs.move(src, dst, overwrite=overwrite)
            return f"Moved {src} -> {dst}"
        except FileNotFoundError:
            return f"Error: file not found: {src}"
        except FileExistsError:
            if not overwrite:
                return f"Error: dst exists and overwrite=False: {dst}"
            # overwrite=True still surfaced a collision: on the DB backend two runs may
            # have moved onto {dst} at once; on local disk a parent segment may be a file.
            return f"Error: could not move to {dst}; it may have changed concurrently. Retry or use another name."
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"move_file failed: {e}")
            return f"Error: {e}"

    def delete_file(
        self,
        path: str,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Delete a file. This cannot be undone.

        :param path: File path to delete.
        :return: Success message, or an error if the file does not exist.
        """
        try:
            fs = self._resolved(run_context, agent, team)
            if not fs.delete(path):
                return f"Error: file not found: {path}"
            return f"Deleted {path}"
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"delete_file failed: {e}")
            return f"Error: {e}"

    # ------------------------------------------------------------------
    # Async siblings
    # ------------------------------------------------------------------

    async def aread_file(
        self,
        path: str,
        start_line: Optional[int] = None,
        end_line: Optional[int] = None,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``read_file``."""
        try:
            log_debug(f"read_file: {path}")
            fs = self._resolved(run_context, agent, team)
            contents = await fs.aread(path)
            if contents is None:
                return f"Error: file not found: {path}"
            total = _line_count(contents)
            if total == 0:
                return f"({path} is empty)"
            if start_line is None and end_line is None:
                if len(contents) > _MAX_READ_CHARS:
                    return (
                        f"Error: file too long to read whole ({len(contents)} chars, {total} lines; "
                        f"limit {_MAX_READ_CHARS} chars). Read a range with start_line/end_line, or "
                        "use search_content first: it reports each matching file's first-match line."
                    )
                return _format_with_line_numbers(contents, start_line=1)
            start = start_line if start_line is not None else 1
            end = end_line if end_line is not None else total
            # Report a bad range instead of returning an empty string. An empty result
            # is indistinguishable from an empty file and gives the caller nothing to
            # correct, so every out-of-range case names the file's real line count.
            if start < 1:
                return f"Error: start_line must be 1 or greater (got {start})."
            if end < 1:
                return f"Error: end_line must be 1 or greater (got {end})."
            # Past-EOF before inverted-range: when end_line is omitted it defaults to
            # the line count, so a start past the end would otherwise be reported as
            # an end_line problem for a parameter the caller never passed.
            if start > total:
                return f"Error: start_line {start} is past the end of {path}, which has {total} lines."
            if end < start:
                return f"Error: end_line {end} is before start_line {start}."
            lines = contents.split("\n")
            chunk = "\n".join(lines[start - 1 : min(end, total)])
            return _format_with_line_numbers(chunk, start_line=start)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"read_file failed: {e}")
            return f"Error: {e}"

    async def alist_files(
        self,
        directory: str = ".",
        pattern: Optional[str] = None,
        recursive: bool = False,
        max_depth: int = 3,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``list_files``."""
        try:
            fs = self._resolved(run_context, agent, team)
            metas = await fs.alist(directory)
            normalized_directory = normalize_directory(directory)
            prefix_len = 0 if not normalized_directory else len(normalized_directory.split("/"))
            # Entries appear down to max_depth levels of nesting below `directory`;
            # the boundary directory is itself enumerated, so paths carry up to
            # max_depth + 1 segments below it.
            depth_cap = max_depth + 1 if recursive else 1

            file_entries: List[Dict[str, Union[str, None]]] = []
            dir_paths: set = set()
            for meta in metas:
                segments = meta.path.split("/")
                rel = segments[prefix_len:]
                if len(rel) <= depth_cap:
                    # An empty pattern means no filter: Workspace truthiness, not `is None`
                    # (models do pass pattern="").
                    if not pattern or fnmatch(segments[-1], pattern):
                        file_entries.append(
                            {
                                "path": meta.path,
                                "type": "file",
                                "size": _format_size(meta.size_bytes),
                                "updated": _format_time(meta.updated_at),
                            }
                        )
                for k in range(1, min(len(rel) - 1, depth_cap) + 1):
                    dir_path = "/".join(segments[: prefix_len + k])
                    if not pattern or fnmatch(dir_path.split("/")[-1], pattern):
                        dir_paths.add(dir_path)

            sorted_dirs = sorted(dir_paths, key=path_sort_key)
            truncated_dirs = 0
            if len(sorted_dirs) > _MAX_DIR_ENTRIES:
                truncated_dirs = len(sorted_dirs) - _MAX_DIR_ENTRIES
                sorted_dirs = sorted_dirs[:_MAX_DIR_ENTRIES]
            dir_entries: List[Dict[str, Union[str, None]]] = [
                {"path": dir_path, "type": "dir", "size": None, "updated": None} for dir_path in sorted_dirs
            ]

            # Cap files as well as dirs. The namespace quota bounds total BYTES, not
            # entry count, so a namespace of many tiny files would otherwise dump an
            # unbounded listing straight into the model's context.
            file_entries.sort(key=lambda e: path_sort_key(str(e["path"])))
            truncated_files = 0
            if len(file_entries) > _MAX_DIR_ENTRIES:
                truncated_files = len(file_entries) - _MAX_DIR_ENTRIES
                file_entries = file_entries[:_MAX_DIR_ENTRIES]

            entries = sorted(file_entries + dir_entries, key=lambda e: path_sort_key(str(e["path"])))
            if truncated_files:
                entries.append(
                    {"path": f"...and {truncated_files} more", "type": "file", "size": None, "updated": None}
                )
            if truncated_dirs:
                entries.append({"path": f"...and {truncated_dirs} more", "type": "dir", "size": None, "updated": None})

            current_usage = await fs.ausage()
            return json.dumps(
                {
                    "directory": directory,
                    "pattern": pattern,
                    "recursive": recursive,
                    "files": entries,
                    "usage": {
                        "files": current_usage.file_count,
                        "bytes_used": current_usage.total_bytes,
                        "bytes_limit": fs.max_namespace_bytes,
                    },
                },
                indent=2,
            )
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"list_files failed: {e}")
            return f"Error: {e}"

    async def asearch_content(
        self,
        query: str,
        directory: str = ".",
        limit: int = 10,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``search_content``."""
        try:
            if not query or not query.strip():
                return "Error: query cannot be empty"
            fs = self._resolved(run_context, agent, team)
            matches = await fs.asearch(query, directory=directory, limit=limit)
            files = [
                {
                    "file": match.path,
                    "line": match.line,
                    "matches": match.match_count,
                    "size": _format_size(match.size_bytes),
                    "snippet": match.snippet,
                }
                for match in matches
            ]
            return json.dumps({"query": query, "matches_found": len(files), "files": files}, indent=2)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"search_content failed: {e}")
            return f"Error: {e}"

    async def acheck_lines(
        self,
        lines: List[str],
        directory: str = ".",
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``check_lines``."""
        try:
            fs = self._resolved(run_context, agent, team)
            result = await fs.acontains(lines, directory=directory)
            return json.dumps({"found": result.found, "missing": result.missing}, indent=2)
        except InvalidPathError as e:
            return f"Error: {e}"
        except Exception as e:
            log_error(f"check_lines failed: {e}")
            return f"Error: {e}"

    def _lock_for(self, key: str) -> "asyncio.Lock":
        """The lock for one file, per running event loop.

        An asyncio.Lock binds to the loop that first awaits it, so the cache is
        keyed weakly by loop: a second loop (a fresh asyncio.run, a worker
        thread) gets its own locks instead of one bound to a closed loop.
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is None:
            return asyncio.Lock()
        per_loop = self._write_locks.get(loop)
        if per_loop is None:
            per_loop = {}
            self._write_locks[loop] = per_loop
        lock = per_loop.get(key)
        if lock is None:
            lock = asyncio.Lock()
            per_loop[key] = lock
        return lock

    @asynccontextmanager
    async def _locked(self, *paths: str):
        """Hold the write lock for each named file, acquired in a stable order.

        Sorted so two tool calls naming the same pair (move_file src/dst) cannot
        deadlock by taking them in opposite orders.
        """
        namespace = getattr(self.fs, "namespace", "")
        async with AsyncExitStack() as stack:
            for key in sorted({f"{namespace}:{path}" for path in paths if path}):
                await stack.enter_async_context(self._lock_for(key))
            yield

    async def awrite_file(
        self,
        path: str,
        content: str,
        overwrite: bool = True,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``write_file``."""
        async with self._locked(path):
            try:
                fs = self._resolved(run_context, agent, team)
                meta = await fs.awrite(path, content, overwrite=overwrite)
                return f"Wrote {meta.size_bytes} bytes to {path}"
            except FileExistsError:
                if not overwrite:
                    return f"Error: file exists and overwrite=False: {path}"
                # overwrite=True yet a FileExistsError surfaced: a path segment collides with
                # an existing file on disk. Blaming overwrite here is false and makes the
                # model retry identically.
                return f"Error: cannot write {path}: a parent path segment is an existing file."
            except QuotaExceededError as e:
                return self._quota_error(e, path)
            except InvalidPathError as e:
                return f"Error: {e}"
            except Exception as e:
                log_error(f"write_file failed: {e}")
                return f"Error: {e}"

    async def aappend_file(
        self,
        path: str,
        content: str,
        unique: bool = False,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``append_file``."""
        async with self._locked(path):
            try:
                fs = self._resolved(run_context, agent, team)
                if unique:
                    # Size delta rather than a second copy of the filter: whatever the
                    # dedupe kept is exactly what the file grew by.
                    previous = await fs.aread(path)
                    before_bytes = len(previous.encode("utf-8")) if previous else 0
                    meta = await fs.aappend(path, content, unique=True)
                    added = meta.size_bytes - before_bytes
                    if added <= 0:
                        return f"Appended nothing to {path}: every line was already present (still {meta.size_bytes} bytes)"
                    return f"Appended {added} bytes to {path}, skipping lines already present (now {meta.size_bytes} bytes)"
                meta = await fs.aappend(path, content)
                chunk = build_chunk(content)
                appended_bytes = len(chunk.encode("utf-8")) if chunk else 0
                return f"Appended {appended_bytes} bytes to {path} (now {meta.size_bytes} bytes)"
            except QuotaExceededError as e:
                return self._quota_error(e, path)
            except InvalidPathError as e:
                return f"Error: {e}"
            except Exception as e:
                log_error(f"append_file failed: {e}")
                return f"Error: {e}"

    async def areplace_lines(
        self,
        path: str,
        start_line: int,
        end_line: int,
        content: str = "",
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``replace_lines``."""
        async with self._locked(path):
            try:
                fs = self._resolved(run_context, agent, team)
                meta = await fs.areplace_lines(path, start_line, end_line, content)
                action = "Deleted" if not content else "Replaced"
                return f"{action} lines {start_line}-{end_line} in {path} (now {meta.size_bytes} bytes)"
            except FileNotFoundError:
                return f"Error: file not found: {path}"
            except ValueError as e:
                return f"Error: {e}"
            except QuotaExceededError as e:
                return self._quota_error(e, path)
            except InvalidPathError as e:
                return f"Error: {e}"
            except Exception as e:
                log_error(f"replace_lines failed: {e}")
                return f"Error: {e}"

    async def amove_file(
        self,
        src: str,
        dst: str,
        overwrite: bool = False,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``move_file``."""
        async with self._locked(src, dst):
            try:
                fs = self._resolved(run_context, agent, team)
                await fs.amove(src, dst, overwrite=overwrite)
                return f"Moved {src} -> {dst}"
            except FileNotFoundError:
                return f"Error: file not found: {src}"
            except FileExistsError:
                if not overwrite:
                    return f"Error: dst exists and overwrite=False: {dst}"
                # overwrite=True still surfaced a collision: on the DB backend two runs may
                # have moved onto {dst} at once; on local disk a parent segment may be a file.
                return f"Error: could not move to {dst}; it may have changed concurrently. Retry or use another name."
            except InvalidPathError as e:
                return f"Error: {e}"
            except Exception as e:
                log_error(f"move_file failed: {e}")
                return f"Error: {e}"

    async def adelete_file(
        self,
        path: str,
        *,
        run_context: Optional[RunContext] = None,
        agent: Optional[Agent] = None,
        team: Optional[Team] = None,
    ) -> str:
        """Async variant of ``delete_file``."""
        async with self._locked(path):
            try:
                fs = self._resolved(run_context, agent, team)
                if not await fs.adelete(path):
                    return f"Error: file not found: {path}"
                return f"Deleted {path}"
            except InvalidPathError as e:
                return f"Error: {e}"
            except Exception as e:
                log_error(f"delete_file failed: {e}")
                return f"Error: {e}"


# Async twins use the filesystem's native async operations. Agno builds the async
# agent's tool schema from the ASYNC method's docstring. Give each async method
# the sync method's full documentation
# so an async agent gets the same normative prompt surface (names, param guidance, the
# check_lines contract) instead of a bare "Async variant of ...". The sync docstrings
# stay the single source of truth. (Framework note: the tuple-form async_tools
# registration could copy this automatically for every toolkit; that is a broader
# follow-up, and Workspace has the same degradation.)
for _tool_name in FileSystemTools.FULL_TOOLS:
    _async = getattr(FileSystemTools, "a" + _tool_name)
    _async.__doc__ = getattr(FileSystemTools, _tool_name).__doc__
del _tool_name, _async
