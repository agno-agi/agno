"""Transport adapters over public page search and command outcomes."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Annotated, Any, Literal, Optional

from pydantic import Field

from agno.knowledge.page.search import CompactPageSearch, CompactResult, ConfidenceResult
from agno.knowledge.page.types import PageCommandResult, PageError, SearchResult, tool_error

if TYPE_CHECKING:
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.page.filesystem import PageFileSystem
    from agno.tools.function import Function
    from agno.tools.toolkit import Toolkit

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def command_mcp_tools(files: PageFileSystem, *, tool_name: str, description: str, max_output_bytes: int) -> Toolkit:
    from agno.tools.toolkit import Toolkit

    PageCommandResult(text="").bounded(max_output_bytes)

    def check(result: PageCommandResult) -> PageCommandResult:
        if result.is_error:
            from fastmcp.exceptions import ToolError

            raise ToolError(result.text)
        return result

    def query_pages(command: str) -> PageCommandResult:
        return check(files.run_command_result(command, max_output_bytes=max_output_bytes))

    async def aquery_pages(command: str) -> PageCommandResult:
        return check(await files.arun_command_result(command, max_output_bytes=max_output_bytes))

    query_pages.__name__ = tool_name
    toolkit = Toolkit(name="page_filesystem", tools=[query_pages], async_tools=[(aquery_pages, tool_name)])
    for function in (toolkit.functions[tool_name], toolkit.async_functions[tool_name]):
        function.description = description
        function.annotations = dict(READ_ONLY)
    return toolkit


def page_search_tool(
    knowledge: Knowledge,
    *,
    async_mode: bool,
    transport: Literal["chat", "mcp"],
    tool_name: str,
    description: Optional[str],
    max_output_bytes: int,
    page_output: Optional[CompactPageSearch] = None,
    run_response: Any = None,
) -> Function:
    from agno.tools.function import Function

    if transport not in ("chat", "mcp") or not tool_name.strip():
        raise ValueError("Use a nonempty tool name and chat or mcp transport")
    # The same bound page search itself enforces, so a configured tool cannot build
    # here and then fail invalid_search_output_budget on every call.
    from agno.knowledge.page._coordinator import MAX_JSON_BYTES, MAX_SEARCH_JSON_BYTES

    if type(max_output_bytes) is not int or not MAX_JSON_BYTES <= max_output_bytes <= MAX_SEARCH_JSON_BYTES:
        raise ValueError(f"max_output_bytes must be an integer from {MAX_JSON_BYTES} through {MAX_SEARCH_JSON_BYTES}")

    def present(result: SearchResult, query: str) -> Any:
        if page_output is not None:
            compact = page_output.format(result)
            # References describe exactly the sections the model received.
            if run_response is not None:
                result = result.model_copy(update={"results": result.results[: len(compact["results"])]})
            value: Any = compact if transport == "mcp" else page_output.dumps(compact)
        else:
            value = result if transport == "mcp" else result.model_dump_json()
        if run_response is not None:
            from agno.models.message import MessageReferences

            references = MessageReferences(
                query=query, references=[doc.to_dict() for doc in knowledge._page_documents(result)]
            )
            if run_response.references is None:
                run_response.references = []
            run_response.references.append(references)
        return value

    def failure(exc: Exception) -> str:
        message = exc.code if isinstance(exc, PageError) else "invalid_request"
        if page_output is not None and isinstance(exc, PageError):
            message = page_output.unavailable_message
        if transport == "mcp":
            from fastmcp.exceptions import ToolError

            raise ToolError(message) from exc
        if page_output is not None:
            return json.dumps({"error": message, "results": []}, ensure_ascii=page_output.ensure_ascii)
        return tool_error(exc)

    def search_pages(query: str, alternatives: Optional[list[str]] = None) -> Any:
        """Search indexed documentation by question or identifier, optionally with alternative phrasings."""
        try:
            if page_output is not None:
                result = page_output._search(knowledge, query, alternatives)
            else:
                result = knowledge.search_pages(query, alternatives=alternatives, max_output_bytes=max_output_bytes)
            return present(result, query)
        except (PageError, ValueError) as exc:
            return failure(exc)

    async def asearch_pages(query: str, alternatives: Optional[list[str]] = None) -> Any:
        try:
            if page_output is not None:
                result = await page_output._asearch(knowledge, query, alternatives)
            else:
                result = await knowledge.asearch_pages(
                    query, alternatives=alternatives, max_output_bytes=max_output_bytes
                )
            return present(result, query)
        except (PageError, ValueError) as exc:
            return failure(exc)

    entrypoint = asearch_pages if async_mode else search_pages
    # FastMCP derives the schema from this specific factory instance's annotations.
    if transport == "mcp" and page_output is not None:
        phrase = Annotated[str, Field(min_length=1, max_length=500)]
        entrypoint.__annotations__.update(
            query=phrase,
            alternatives=Optional[Annotated[list[phrase], Field(max_length=3)]],
        )
        entrypoint.__annotations__["return"] = (
            ConfidenceResult if page_output.score_field == "confidence" else CompactResult
        )
    else:
        entrypoint.__annotations__["return"] = SearchResult if transport == "mcp" else str
    function = Function.from_callable(entrypoint, name=tool_name)
    function.description = description or search_pages.__doc__
    function.annotations = dict(READ_ONLY)
    return function
