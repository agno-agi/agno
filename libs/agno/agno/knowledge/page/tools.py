"""Transport adapters over public page search and command outcomes."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Annotated, Any, Literal, Optional

from pydantic import Field, TypeAdapter

from agno.knowledge.page.search import (
    CompactResult,
    ConfidenceResult,
    SearchResultFormat,
    _asearch_pages,
    _search_pages,
)
from agno.knowledge.page.types import PageCommandResult, PageError, SearchResult, tool_error
from agno.tools.function import ToolResult
from agno.utils.callables import _run_bound
from agno.utils.log import log_warning

if TYPE_CHECKING:
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.page.filesystem import PageFileSystem
    from agno.tools.function import Function
    from agno.tools.toolkit import Toolkit

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def _read_only_toolkit(
    sync: Callable,
    asynchronous: Callable,
    *,
    tool_name: str,
    title: Optional[str],
    description: Optional[str],
    toolkit_name: Optional[str] = None,
) -> Toolkit:
    from agno.tools.toolkit import Toolkit

    sync.__name__ = tool_name
    toolkit = Toolkit(name=toolkit_name or tool_name, tools=[sync], async_tools=[(asynchronous, tool_name)])
    for function in (toolkit.functions[tool_name], toolkit.async_functions[tool_name]):
        function.description = description
        function.title = title
        function.annotations = dict(READ_ONLY)
    return toolkit


def command_mcp_tools(
    files: PageFileSystem,
    *,
    tool_name: str,
    description: str,
    max_output_bytes: int,
    title: Optional[str] = None,
    shared: bool = False,
    empty_index_message: Optional[str] = None,
    unavailable_message: Optional[str] = None,
) -> Toolkit:
    from agno.knowledge.page._commands import EMPTY_INDEX
    from agno.knowledge.page.context import _record_revisions

    PageCommandResult(text="").bounded(max_output_bytes)
    for message in (empty_index_message, unavailable_message):
        if message is not None and (
            not isinstance(message, str)
            or not message.strip()
            or PageCommandResult(text=message).bounded(max_output_bytes).truncated
        ):
            raise ValueError("Command messages must be nonempty and fit max_output_bytes")

    def unavailable(run_context: Any) -> ToolResult:
        _record_revisions(run_context)
        return ToolResult(content=unavailable_message or "page_unavailable", is_error=True)

    def present(result: PageCommandResult, run_context: Any) -> PageCommandResult | ToolResult:
        if shared:
            from agno.fs.errors import InvalidPathError
            from agno.knowledge.page.search import to_site_path

            if result.empty_index:
                _record_revisions(run_context)
                return ToolResult(content=empty_index_message or EMPTY_INDEX, is_error=True)
            if "page_unavailable" in result.errors or "command_failed" in result.errors:
                log_warning(f"Page command failed: {', '.join(result.errors)}")
                return unavailable(run_context)

            text = result.text
            visible = len(text)
            if result.truncated and not result.continuation:
                # A byte cut can discard the error on a later operand. Put the
                # notice and diagnostic first, then bound the combined text.
                notice = "[Output truncated. Narrow the path or request fewer lines.]"
                if result._first_file_error:
                    notice += "\n" + result._first_file_error
                text = PageCommandResult(text=notice + "\n" + text).bounded(max_output_bytes).text
                visible = len(text) - len(notice) - 1

            # Only the final prefix reaches the model, even on partial success.
            def site_revisions() -> Iterator[tuple[str, str]]:
                for path, revision in result._visible_revisions(visible).items():
                    try:
                        site_path = to_site_path(path)
                    except (ValueError, InvalidPathError):
                        continue  # A stored name with no site path cannot be cited.
                    yield site_path, revision

            _record_revisions(run_context, site_revisions())
            return ToolResult(content=text, is_error=result.is_error)
        if result.is_error:
            from fastmcp.exceptions import ToolError

            raise ToolError(result.text)
        return result

    def query_pages(command: str, *, run_context: Any = None) -> Any:
        try:
            result = files.run_command_result(command, max_output_bytes=max_output_bytes)
        except Exception as exc:
            if not shared:
                raise
            from agno.knowledge.page._coordinator import _failure

            log_warning(f"Page command failed: {_failure(exc)}")
            return unavailable(run_context)
        return present(result, run_context)

    async def aquery_pages(command: str, *, run_context: Any = None) -> Any:
        try:
            result = await files.arun_command_result(command, max_output_bytes=max_output_bytes)
        except Exception as exc:
            if not shared:
                raise
            from agno.knowledge.page._coordinator import _failure

            log_warning(f"Page command failed: {_failure(exc)}")
            return unavailable(run_context)
        return present(result, run_context)

    for entrypoint in (query_pages, aquery_pages):
        entrypoint.__annotations__["return"] = ToolResult if shared else PageCommandResult
    return _read_only_toolkit(
        query_pages,
        aquery_pages,
        tool_name=tool_name,
        title=title,
        description=description,
        toolkit_name=None if shared else "page_filesystem",
    )


class _InvalidQuery(ValueError):
    """Only locally generated validation messages may reach the caller."""


def page_search_tool(
    knowledge: Knowledge,
    *,
    async_mode: bool,
    transport: Literal["chat", "mcp", "shared"],
    title: Optional[str] = None,
    tool_name: str,
    description: Optional[str],
    max_output_bytes: int,
    search_result_format: Optional[SearchResultFormat] = None,
    run_response: Any = None,
) -> Function | Toolkit:
    from agno.tools.function import Function

    output = SearchResultFormat._resolve(search_result_format, knowledge.search_result_format)
    if transport == "shared" and output is None:
        output = SearchResultFormat()
    if transport not in ("chat", "mcp", "shared") or not tool_name.strip():
        raise ValueError("Use a nonempty tool name and chat, mcp or shared transport")
    # The same bound page search itself enforces, so a configured tool cannot build
    # here and then fail invalid_search_output_budget on every call.
    from agno.knowledge.page._coordinator import MAX_JSON_BYTES, MAX_SEARCH_JSON_BYTES

    if type(max_output_bytes) is not int or not MAX_JSON_BYTES <= max_output_bytes <= MAX_SEARCH_JSON_BYTES:
        raise ValueError(f"max_output_bytes must be an integer from {MAX_JSON_BYTES} through {MAX_SEARCH_JSON_BYTES}")

    if output is not None and max_output_bytes != MAX_SEARCH_JSON_BYTES:
        raise ValueError("Set the byte budget on search_result_format instead of max_output_bytes")

    def present(result: SearchResult, query: str, response: Any) -> Any:
        if output is not None:
            compact, retained, text = output._project(result)
            # References describe exactly the sections the model received.
            if response is not None:
                result = result.model_copy(update={"results": tuple(retained)})
            value: Any = compact if transport == "mcp" else text
            if transport == "shared":
                value = ToolResult(content=text, structured_content=compact)
        else:
            value = result if transport == "mcp" else result.model_dump_json()
        if response is not None:
            from agno.models.message import MessageReferences

            references = MessageReferences(
                query=query, references=[doc.to_dict() for doc in knowledge._page_documents(result)]
            )
            if response.references is None:
                response.references = []
            response.references.append(references)
        return value

    def failure(exc: Exception) -> str | ToolResult:
        if transport != "shared" and not isinstance(exc, (PageError, ValueError)):
            raise exc
        if isinstance(exc, _InvalidQuery):
            message = str(exc)
        elif output is not None and (transport == "shared" or isinstance(exc, PageError)):
            message = output.unavailable_message
        else:
            message = exc.code if isinstance(exc, PageError) else "invalid_request"
        if transport == "mcp":
            from fastmcp.exceptions import ToolError

            raise ToolError(message) from exc
        if output is not None:
            text = output._error_json(message)
            if transport == "shared":
                return ToolResult(content=text, is_error=True, mcp_error=message)
            return text
        return tool_error(exc)

    def validate(query: str, alternatives: Optional[list[str]], extra: dict) -> None:
        if extra:
            raise _InvalidQuery("unexpected argument: use only query and alternatives")
        if not isinstance(query, str) or not query.strip() or len(query) > 500:
            raise _InvalidQuery("query must be a nonblank string of up to 500 characters")
        if alternatives is not None and (
            not isinstance(alternatives, list)
            or len(alternatives) > 3
            or any(not isinstance(q, str) or not q.strip() or len(q) > 500 for q in alternatives)
        ):
            raise _InvalidQuery("alternatives must be a list of up to 3 nonblank strings of up to 500 characters each")

    def response_for(run_context: Any) -> Any:
        # Shared MCP calls have their own context with no active Agent or Team.
        if transport == "shared" and run_context is not None:
            return run_context._reference_output()
        return run_response

    def search_pages(
        query: str = "", alternatives: Optional[list[str]] = None, *, run_context: Any = None, **extra: Any
    ) -> Any:
        """Search indexed documentation by question or identifier, optionally with alternative phrasings."""
        try:
            if transport == "shared":
                validate(query, alternatives, extra)
            if output is not None:
                result = _search_pages(knowledge, query, alternatives)
            else:
                result = knowledge.search_pages(query, alternatives=alternatives, max_output_bytes=max_output_bytes)
            return present(result, query, response_for(run_context))
        except Exception as exc:
            return failure(exc)

    async def asearch_pages(
        query: str = "", alternatives: Optional[list[str]] = None, *, run_context: Any = None, **extra: Any
    ) -> Any:
        try:
            if transport == "shared":
                validate(query, alternatives, extra)
            if output is not None:
                result = await _asearch_pages(knowledge, query, alternatives)
            else:
                result = await knowledge.asearch_pages(
                    query, alternatives=alternatives, max_output_bytes=max_output_bytes
                )
            return present(result, query, response_for(run_context))
        except Exception as exc:
            return failure(exc)

    # Keep the original required arguments and signature for chat and typed MCP.
    def search(query: str, alternatives: Optional[list[str]] = None) -> Any:
        return search_pages(query, alternatives)

    async def asearch(query: str, alternatives: Optional[list[str]] = None) -> Any:
        return await asearch_pages(query, alternatives)

    for handler in (search, asearch, search_pages, asearch_pages):
        _run_bound(handler, run_response)

    entrypoint = asearch if async_mode else search
    if transport in ("mcp", "shared") and output is not None:
        phrase = Annotated[str, Field(min_length=1, max_length=500)]
        phrases = Optional[Annotated[list[phrase], Field(max_length=3)]]
        schema = ConfidenceResult if output.score_field == "confidence" else CompactResult
        entrypoint.__annotations__.update(query=phrase, alternatives=phrases)
        entrypoint.__annotations__["return"] = schema
        if transport == "shared":
            for handler in (search_pages, asearch_pages):
                handler.__annotations__["return"] = ToolResult
            toolkit = _read_only_toolkit(
                search_pages,
                asearch_pages,
                tool_name=tool_name,
                title=title,
                description=description or search_pages.__doc__,
            )
            for function in (toolkit.functions[tool_name], toolkit.async_functions[tool_name]):
                function.output_schema = schema
                # Keep the same bounds as MCP. Validate in the tool so bad model
                # arguments return a readable ToolResult instead of a traceback.
                function.parameters = {
                    "type": "object",
                    "required": ["query"],
                    "additionalProperties": False,
                    "properties": {
                        "query": TypeAdapter(phrase).json_schema(),
                        "alternatives": TypeAdapter(phrases).json_schema(),
                    },
                }
                function.skip_entrypoint_processing = True
            return toolkit
    else:
        entrypoint.__annotations__["return"] = SearchResult if transport == "mcp" else str
    function = Function.from_callable(entrypoint, name=tool_name)
    function.description = description or search_pages.__doc__
    function.title = title
    function.annotations = dict(READ_ONLY)
    return function


def page_read_tool(
    knowledge: Knowledge, *, tool_name: str, title: Optional[str], description: Optional[str]
) -> Toolkit:
    from agno.fs.errors import InvalidPathError
    from agno.knowledge.page.context import _record_revisions
    from agno.knowledge.page.search import to_page_path, to_site_path
    from agno.knowledge.page.types import PageRead

    if not tool_name.strip():
        raise ValueError("Use a nonempty tool name")

    def present(page: PageRead, run_context: Any) -> ToolResult:
        path = to_site_path(page.path)
        _record_revisions(run_context, iter([(path, page.revision)]))
        result = page.model_copy(update={"path": path})
        return ToolResult(content=result.model_dump_json(), structured_content=result.model_dump())

    def read_page(
        path: str, revision: Optional[str] = None, offset: int = 0, max_chars: int = 12000, *, run_context: Any = None
    ) -> ToolResult:
        """Read a published page using the path and optional revision from search.
        Continue with next_offset and the same revision. Request 1 to 24000 characters.
        If the page changed, search again.
        """
        try:
            page = knowledge.read_page(to_page_path(path), revision=revision, offset=offset, max_chars=max_chars)
            return present(page, run_context)
        except (PageError, ValueError, InvalidPathError) as exc:
            _record_revisions(run_context)
            return ToolResult(content=tool_error(exc), is_error=True)

    async def aread_page(
        path: str, revision: Optional[str] = None, offset: int = 0, max_chars: int = 12000, *, run_context: Any = None
    ) -> ToolResult:
        try:
            page = await knowledge.aread_page(to_page_path(path), revision=revision, offset=offset, max_chars=max_chars)
            return present(page, run_context)
        except (PageError, ValueError, InvalidPathError) as exc:
            _record_revisions(run_context)
            return ToolResult(content=tool_error(exc), is_error=True)

    toolkit = _read_only_toolkit(
        read_page, aread_page, tool_name=tool_name, title=title, description=description or read_page.__doc__
    )
    for function in (toolkit.functions[tool_name], toolkit.async_functions[tool_name]):
        function.output_schema = PageRead
    return toolkit
