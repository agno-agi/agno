"""One pair of page tools, registered on both sides of the AgentOS boundary."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastmcp import Client

from agno.agent import Agent
from agno.agent._tools import parse_tools
from agno.knowledge import Knowledge
from agno.knowledge.page import (
    GrepResult,
    PageCommandResult,
    PageError,
    PageFileSystem,
    PageList,
    PageNotFound,
    SearchHit,
    SearchResult,
    SearchResultFormat,
    SearchUnavailable,
)
from agno.knowledge.page._commands import EMPTY_INDEX, run_command_result
from agno.models.response import ModelResponse
from agno.os import AgentOS, MCPConfig
from agno.os.mcp import build_mcp_server
from agno.run.agent import RunOutput
from agno.team import Team
from agno.tools import ToolResult
from agno.tools.function import FunctionCall
from tests.unit.agent.test_tool_execution_toolkit import ScriptedModel

SEARCH = "Search sections.\n\nExamples:\n    Look up a setting.\n\nReturns:\n    Check for omitted sections."
BROWSE = "Browse files.\n\nExamples:\n    cat /guide\n\nNotes:\n    Follow continuation guidance."
ARGS = {"query": "  A  b ", "alternatives": ["a b", "X", "x"]}
HIT = SearchHit(
    path="/guide.md",
    title="Guide",
    url="https://example.org/guide/",
    revision="r1",
    content="First",
    chunk_id="one",
    score=0.81234,
    rank=1,
)
RESULT = SearchResult(
    results=(HIT, HIT.model_copy(update={"chunk_id": "two", "rank": 2, "content": "界" * 500})),
    partial=True,
    warnings=("alternative_unavailable",),
    truncated=True,
    omitted_count=1,
)


@pytest.fixture
def docs():
    knowledge = Knowledge()
    knowledge.page_store = object()
    knowledge.search_pages = Mock(return_value=RESULT)
    knowledge.asearch_pages = AsyncMock(return_value=RESULT)
    knowledge.list_pages = Mock(return_value=PageList(pages=()))
    knowledge.grep_pages = Mock(return_value=GrepResult())
    knowledge.read_page = Mock(side_effect=PageNotFound())
    return knowledge


def tools_for(docs, files, field="score", response=None, budget=32_000):
    output = SearchResultFormat(
        score_field=field,
        max_output_bytes=400,
        score_precision=3,
        strip_trailing_slash=True,
        unavailable_message="Search offline",
    )
    return [
        *docs.get_tools(
            page_results=True,
            search_result_format=output,
            transport="shared",
            run_response=response,
            tool_name="find_docs",
            tool_title="Find Docs",
            tool_description=SEARCH,
        ),
        files.tools(
            transport="shared",
            tool_name="browse",
            tool_title="Browse",
            description=BROWSE,
            empty_index_message="No index",
            unavailable_message="Files offline",
            max_output_bytes=budget,
        ),
    ]


def captured_warnings(monkeypatch, module):
    """Agno's logger sets propagate=False, so caplog never sees these."""
    messages = []
    monkeypatch.setattr(module, "log_warning", lambda message, *a, **k: messages.append(str(message)))
    return messages


def check_bounds(properties):
    query = properties["query"]
    assert query["minLength"] == 1 and query["maxLength"] == 500
    alternatives = properties["alternatives"]
    array = alternatives.get("anyOf", [alternatives])[0]
    assert array["maxItems"] == 3
    assert array["items"]["minLength"] == 1 and array["items"]["maxLength"] == 500


@pytest.mark.parametrize("field", ["score", "confidence"])
@pytest.mark.parametrize("async_mode", [False, True])
async def test_one_registration_for_model_and_mcp(docs, field, async_mode):
    files = PageFileSystem(knowledge=docs)
    response = RunOutput()
    tools = tools_for(docs, files, field, response)
    expected = {
        "results": [
            {
                "title": "Guide",
                "url": HIT.url.rstrip("/"),
                "path": "/guide",
                "revision": "r1",
                "content": "First",
                field: 0.812,
            }
        ],
        "partial": True,
        "warnings": ["alternative_unavailable"],
        "truncated": True,
        "omitted_count": 2,
    }
    agent = Agent(id="manual", tools=tools)

    search, browse = parse_tools(agent, model=ScriptedModel([]), tools=tools, async_mode=async_mode)
    assert search.to_dict()["description"] == SEARCH and browse.to_dict()["description"] == BROWSE
    check_bounds(search.parameters["properties"])
    call = FunctionCall(function=search, arguments=ARGS)
    execution = await call.aexecute() if async_mode else call.execute()
    assert execution.status == "success" and isinstance(execution.result, ToolResult)
    assert json.loads(execution.result.content) == execution.result.structured_content == expected
    assert len(execution.result.content.encode()) <= 400
    assert [r["content"] for r in response.references[0].references] == ["First"]
    backend = docs.asearch_pages if async_mode else docs.search_pages
    backend.assert_called_once_with("A b", alternatives=["X"], max_output_bytes=32000)

    server = build_mcp_server(AgentOS(agents=[agent], mcp=MCPConfig(tools=tools, default_tools=False)))
    command = AsyncMock(wraps=files.arun_command_result)
    files.arun_command_result = command
    async with Client(server) as client:
        catalog = {item.name: item for item in await client.list_tools()}
        assert set(catalog) == {"find_docs", "browse"}
        for name, title, description in (("find_docs", "Find Docs", SEARCH), ("browse", "Browse", BROWSE)):
            item = catalog[name]
            assert item.title == title and item.description == description
            hints = item.annotations
            assert (
                hints.read_only_hint
                and hints.idempotent_hint
                and not hints.destructive_hint
                and not hints.open_world_hint
            )
        check_bounds(catalog["find_docs"].input_schema["properties"])
        schema = catalog["find_docs"].output_schema["properties"]["results"]["items"]
        assert set(schema["required"]) == set(expected["results"][0])
        result = await client.call_tool("find_docs", ARGS)
        assert not result.is_error and result.structured_content == json.loads(result.content[0].text) == expected
        assert docs.asearch_pages.await_count == 1 + int(async_mode)
        assert len(response.references) == 1  # MCP never appends to the direct caller's response.
        docs.asearch_pages.return_value = SearchResult()
        assert (await client.call_tool("find_docs", ARGS)).structured_content == {"results": []}
        for bad in [
            {},
            {"query": "ok", "unknown": "extra"},
            {"query": ""},
            {"query": " "},
            {"query": "x" * 501},
            {"query": "x", "alternatives": [" "]},
            {"query": "x", "alternatives": ["x" * 501]},
            {"query": "x", "alternatives": ["a"] * 4},
        ]:
            invalid = await client.call_tool("find_docs", bad, raise_on_error=False)
            assert invalid.is_error and "page_search_tool" not in invalid.content[0].text
        assert docs.asearch_pages.await_count == 2 + int(async_mode)
        docs.asearch_pages.side_effect = ValueError("private")
        error = await client.call_tool("find_docs", ARGS, raise_on_error=False)
        assert error.is_error and error.content[0].text == "Search offline"
        for cmd, message in (("ls /", "No index"), ("bad", "unsupported command"), ("cat /bad", "no such file")):
            failure = await client.call_tool("browse", {"command": cmd}, raise_on_error=False)
            assert failure.is_error and message in failure.content[0].text
        docs.list_pages.side_effect = RuntimeError("private")
        failure = await client.call_tool("browse", {"command": "ls /"}, raise_on_error=False)
        assert failure.is_error and failure.content[0].text == "Files offline"
        command.side_effect = None
        command.return_value = PageCommandResult(text=EMPTY_INDEX)
        success = await client.call_tool("browse", {"command": "cat /guide"})
        assert not success.is_error and success.content[0].text == EMPTY_INDEX
        assert command.await_count == 5


@pytest.mark.parametrize("async_mode", [False, True])
async def test_shared_search_failures(docs, async_mode):
    (kit,) = docs.get_tools(page_results=True, transport="shared")
    function = (kit.async_functions if async_mode else kit.functions)["search_pages"]
    backend = docs.asearch_pages if async_mode else docs.search_pages

    async def fail(arguments):
        call = FunctionCall(function=function, arguments=arguments)
        execution = await call.aexecute() if async_mode else call.execute()
        assert execution.status == "failure" and execution.result.is_error
        assert json.loads(execution.result.content) == {"error": execution.result.mcp_error, "results": []}
        return execution.result.mcp_error

    assert "query" in await fail({})
    assert "unexpected" in await fail({"query": "ok", "unknown": "private"})
    for q in ("", "  ", "x" * 501, 12):
        assert "query" in await fail({"query": q})
    for alternatives in ("bad", [None], [" "], ["x" * 501], ["a"] * 4):
        assert "alternatives" in await fail({"query": "ok", "alternatives": alternatives})
    backend.assert_not_called()
    for failure in (SearchUnavailable(), RuntimeError("private"), ValueError("private")):
        backend.side_effect = failure
        assert await fail(ARGS) == "search_unavailable"
    assert backend.call_count == 3


@pytest.mark.parametrize("async_mode", [False, True])
async def test_shared_search_logs_hidden_failures(docs, async_mode, monkeypatch):
    import agno.knowledge.page.search as search_module

    warnings = captured_warnings(monkeypatch, search_module)
    (kit,) = docs.get_tools(page_results=True, transport="shared")
    function = (kit.async_functions if async_mode else kit.functions)["search_pages"]
    backend = docs.asearch_pages if async_mode else docs.search_pages

    async def error(arguments):
        call = FunctionCall(function=function, arguments=arguments)
        execution = await call.aexecute() if async_mode else call.execute()
        return execution.result.mcp_error

    assert "query" in await error({"query": ""})
    assert warnings == []
    wrapped = SearchUnavailable()
    wrapped.__cause__ = RuntimeError("private")
    for failure in (RuntimeError("private"), wrapped):
        backend.side_effect = failure
        assert await error(ARGS) == "search_unavailable"
        (message,) = warnings
        assert message.startswith("Page search failed:") and "RuntimeError" in message
        warnings.clear()


@pytest.mark.parametrize("as_team", [False, True])
@pytest.mark.parametrize("async_mode", [False, True])
async def test_shared_calls_in_a_real_run(docs, as_team, async_mode):
    def request(name, args):
        return ModelResponse(
            role="assistant",
            tool_calls=[{"id": name, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}],
        )

    files = PageFileSystem(knowledge=docs)
    backend = docs.asearch_pages if async_mode else docs.search_pages
    backend.side_effect = [RuntimeError("private"), RESULT, RESULT]
    model = ScriptedModel(
        [
            request("find_docs", {}),
            request("find_docs", {"query": "ok", "unknown": "extra"}),
            request("find_docs", ARGS),
            request("browse", {"command": "ls /"}),
            request("find_docs", {"query": "retry"}),
            ModelResponse(role="assistant", content="Done"),
        ]
    )
    standalone = RunOutput() if as_team else None
    options = dict(model=model, tools=tools_for(docs, files, response=standalone), telemetry=False)
    runner = Team(members=[Agent(name="member", model=ScriptedModel([]))], **options) if as_team else Agent(**options)
    response = await runner.arun("Find it") if async_mode else runner.run("Find it")
    from agno.scorer import ToolCallScorer

    missing, unexpected, search, command, retry = response.tools
    contract = ToolCallScorer(validate_results=["find_docs"])
    assert not contract.score(response).passed
    assert contract.score(RunOutput(tools=[retry])).passed
    assert missing.tool_call_error and "query" in json.loads(missing.result)["error"]
    assert unexpected.tool_call_error and "unexpected" in json.loads(unexpected.result)["error"]
    assert search.tool_call_error and json.loads(search.result) == {"error": "Search offline", "results": []}
    assert command.tool_call_error and command.result == "No index"
    assert not retry.tool_call_error and json.loads(retry.result)["results"][0]["content"] == "First"
    assert backend.call_count == 2
    if standalone is not None:
        assert standalone.references is None
    assert [r.query for r in response.references] == ["retry"]
    assert [r["content"] for r in response.references[0].references] == ["First"]

    model._responses = [request("find_docs", {"query": "next"}), ModelResponse(role="assistant", content="Done")]
    followup = await runner.arun("Again") if async_mode else runner.run("Again")
    assert [r.query for r in followup.references] == ["next"]
    assert [r.query for r in response.references] == ["retry"]


def test_empty_index_is_local_typed_status():
    result = run_command_result("ls /", {})
    assert result.text == EMPTY_INDEX and result.empty_index and not result.is_error and not result.errors
    assert (
        "empty_index" not in result.model_dump()
        and "empty_index" not in PageCommandResult.model_json_schema()["properties"]
    )
    for cmd in ("cat /missing", "bad", "ls / /missing"):
        missing = run_command_result(cmd, {})
        assert missing.is_error and not missing.empty_index


@pytest.mark.parametrize("async_mode", [False, True])
async def test_shared_command_limits_and_errors(docs, async_mode):
    files = PageFileSystem(knowledge=docs, max_output_chars=100)
    _, kit = tools_for(docs, files, budget=1024)
    function = (kit.async_functions if async_mode else kit.functions)["browse"]

    async def invoke(cmd, failure=False):
        call = FunctionCall(function=function, arguments={"command": cmd})
        execution = await call.aexecute() if async_mode else call.execute()
        assert execution.status == ("failure" if failure else "success")
        return execution.result.content

    docs.list_pages.return_value = PageList.model_construct(pages=(SimpleNamespace(path="/guide.md"),))
    docs.read_page = Mock(return_value=SimpleNamespace(text=(EMPTY_INDEX + "\n") * 40, revision="r", next_offset=None))
    text = await invoke("cat /guide")
    assert EMPTY_INDEX in text and "continue with tail" in text
    docs.read_page.assert_called_once()
    docs.read_page.side_effect = PageNotFound()
    assert "no such file" in await invoke("cat /absent", True)
    assert "no matches" in await invoke("rg absent /")
    docs.grep_pages.return_value = GrepResult(complete=False, stop_reason="deadline")
    assert "stopped at deadline" in await invoke("rg word /")
    files.max_output_chars = 30_000
    docs.read_page.side_effect = None
    docs.read_page.return_value.text = '界"\n' * 2000
    clipped = await invoke("cat /guide")
    assert "Output truncated" in clipped and "tail -n" not in clipped
    assert len(json.dumps({"content": clipped}, ensure_ascii=False).encode()) <= 1024
    for error in (PageError(), TimeoutError(), RuntimeError("private")):
        docs.list_pages.side_effect = error
        assert await invoke("ls /", True) == "Files offline"


@pytest.mark.parametrize("async_mode", [False, True])
async def test_command_reads_record_the_first_chunk_revision(docs, async_mode):
    files = PageFileSystem(knowledge=docs)

    async def run(command):
        return await files.arun_command_result(command) if async_mode else files.run_command_result(command)

    for command in ("cat /guide", "head -1 /guide", "wc /guide"):
        docs.read_page = Mock(return_value=SimpleNamespace(text="# Guide\n", revision="r1", next_offset=None))
        assert (await run(command))._read_revisions == {"/guide.md": "r1"}
    docs.read_page = Mock(
        side_effect=[
            SimpleNamespace(text="# Guide\n", revision="r1", next_offset=24000),
            SimpleNamespace(text="end\n", revision="r1", next_offset=None),
        ]
    )
    assert (await run("cat /guide"))._read_revisions == {"/guide.md": "r1"}
    assert docs.read_page.call_args.kwargs["revision"] == "r1"


@pytest.mark.parametrize("async_mode", [False, True])
async def test_shared_command_records_revisions_the_model_received(docs, async_mode):
    from agno.knowledge.page.context import _observations
    from agno.run.base import RunContext

    files = PageFileSystem(knowledge=docs)
    _, kit = tools_for(docs, files)
    function = (kit.async_functions if async_mode else kit.functions)["browse"]
    function._run_context = RunContext(run_id="run", session_id="s")
    pages = {"/guide.md": "r1", "/guide/..md": "r2"}

    def read(path, **kwargs):
        if path == "/broken.md":
            raise PageError()
        if path not in pages:
            raise PageNotFound()
        return SimpleNamespace(text="# Guide\n", revision=pages[path], next_offset=None)

    docs.read_page = Mock(side_effect=read)
    docs.list_pages.return_value = PageList.model_construct(pages=tuple(SimpleNamespace(path=p) for p in pages))

    async def invoke(cmd):
        scope = {}
        token = _observations.set(scope)
        try:
            call = FunctionCall(function=function, arguments={"command": cmd})
            execution = await call.aexecute() if async_mode else call.execute()
        finally:
            _observations.reset(token)
        return execution, scope["run"].revisions if "run" in scope else {}

    execution, recorded = await invoke("cat /guide /missing")
    assert execution.result.is_error and "# Guide" in execution.result.content
    assert "/missing" in execution.result.content
    assert recorded == {"/guide": {"r1"}}
    execution, recorded = await invoke("cat /guide /broken")
    assert execution.result.content == "Files offline" and not recorded
    execution, recorded = await invoke("cat /guide /guide/..md")
    assert execution.status == "success" and execution.result.content.count("# Guide") == 2
    assert recorded == {"/guide": {"r1"}}


@pytest.mark.parametrize("async_mode", [False, True])
async def test_shared_command_logs_hidden_failures(docs, async_mode, monkeypatch):
    import agno.knowledge.page.tools as tools_module

    warnings = captured_warnings(monkeypatch, tools_module)
    files = PageFileSystem(knowledge=docs)
    _, kit = tools_for(docs, files)
    function = (kit.async_functions if async_mode else kit.functions)["browse"]

    async def invoke(cmd):
        call = FunctionCall(function=function, arguments={"command": cmd})
        execution = await call.aexecute() if async_mode else call.execute()
        return execution.result.content

    docs.list_pages.side_effect = RuntimeError("private")
    assert await invoke("ls /") == "Files offline"
    (message,) = warnings
    assert message.startswith("Page command failed:") and "RuntimeError" in message
    warnings.clear()
    docs.list_pages.side_effect = None
    docs.read_page = Mock(side_effect=PageError())
    assert await invoke("cat /guide") == "Files offline"
    (message,) = warnings
    assert message.startswith("Page command failed:")


async def test_empty_index_keeps_existing_chat_and_mcp_contracts(docs):
    files = PageFileSystem(knowledge=docs)
    chat = files.tools().functions["query_pages"]
    assert FunctionCall(function=chat, arguments={"command": "ls /"}).execute().result == EMPTY_INDEX
    server = build_mcp_server(
        AgentOS(agents=[Agent(id="docs")], mcp=MCPConfig(default_tools=False, tools=[files.tools(transport="mcp")]))
    )
    async with Client(server) as client:
        (item,) = await client.list_tools()
        assert "empty_index" not in item.output_schema["properties"]
        result = await client.call_tool("query_pages", {"command": "ls /"})
        assert not result.is_error and result.structured_content == PageCommandResult(text=EMPTY_INDEX).model_dump(
            mode="json"
        )
    docs.search_pages.side_effect = SearchUnavailable()
    (search,) = docs.get_tools(page_results=True, search_result_format=SearchResultFormat())
    chat_result = FunctionCall(function=search, arguments=ARGS).execute()
    assert chat_result.status == "success" and json.loads(chat_result.result)["error"] == "search_unavailable"


@pytest.mark.parametrize("async_mode", [False, True])
async def test_command_worker_deadline(docs, async_mode):
    from threading import Event

    release = Event()
    files = PageFileSystem(knowledge=docs, command_seconds=0.05)
    docs.list_pages.side_effect = lambda **kwargs: release.wait(2) and PageList(pages=())
    _, kit = tools_for(docs, files)
    function = (kit.async_functions if async_mode else kit.functions)["browse"]
    call = FunctionCall(function=function, arguments={"command": "ls /"})
    try:
        execution = await call.aexecute() if async_mode else call.execute()
        assert execution.status == "failure" and execution.result.content == "Files offline"
    finally:
        release.set()


def test_custom_command_messages_must_fit(docs):
    files = PageFileSystem(knowledge=docs)
    for option in ["empty_index_message", "unavailable_message"]:
        with pytest.raises(ValueError, match="shared"):
            files.tools(**{option: "offline"})
        for message in [" ", "界" * 500]:
            with pytest.raises(ValueError, match="max_output_bytes"):
                files.tools(**{option: message}, max_output_bytes=1024, transport="shared")


@pytest.mark.parametrize("budget", [1024, 32000])
async def test_shared_command_reports_missing_file_after_large_page(docs, budget):
    files = PageFileSystem(knowledge=docs)
    docs.list_pages.return_value = PageList.model_construct(pages=(SimpleNamespace(path="/guide.md"),))

    def read(path, **kwargs):
        if path != "/guide.md":
            raise PageNotFound()
        return SimpleNamespace(text="示例行\\n" * 4000, revision="r", next_offset=None)

    docs.read_page.side_effect = read
    _, kit = tools_for(docs, files, budget=budget)
    args = {"command": "cat /guide /missing"}
    execution = FunctionCall(function=kit.functions["browse"], arguments=args).execute()
    assert execution.status == "failure"
    message = execution.result.content
    assert "示例行" in message and "/missing" in message and "no such file" in message and "truncated" in message
    assert len(json.dumps({"content": message}, ensure_ascii=False).encode()) <= budget
    server = build_mcp_server(AgentOS(agents=[Agent(id="docs")], mcp=MCPConfig(default_tools=False, tools=[kit])))
    async with Client(server) as client:
        error = await client.call_tool("browse", args, raise_on_error=False)
        assert error.is_error and error.content[0].text == message


async def test_search_and_filesystem_factory_defaults(docs):
    files = PageFileSystem(knowledge=docs)
    search, browse = await docs.asearch_tool(), await files.atool()
    assert list(search.get_functions()) == list(search.get_async_functions()) == ["search_pages"]
    assert list(browse.get_functions()) == list(browse.get_async_functions()) == ["query_pages"]
    for kit in (search, browse):
        for fn in [*kit.functions.values(), *kit.async_functions.values()]:
            assert fn.title is None and fn.description and fn.annotations["readOnlyHint"]
    assert (await search.ainvoke(query=" ")).is_error
    docs.asearch_pages.assert_not_called()
    assert (await browse.ainvoke(command="ls /")).is_error
    assert browse.invoke(command="ls /").content == EMPTY_INDEX
    docs.list_pages.side_effect = RuntimeError("private")
    offline = files.tool(unavailable_message="Offline").invoke(command="ls /")
    assert offline.is_error and offline.content == "Offline"
    docs.search_pages.side_effect = SearchUnavailable()
    assert search.invoke(query="ok").is_error
    with pytest.raises(ValueError, match="page_store"):
        Knowledge().search_tool()
    assert Knowledge().get_tools()[0].name == "search_knowledge_base"


async def test_same_tool_across_python_agent_team_mcp_context_and_evaluation(docs):
    from agno.eval import SearchCase, SearchEval
    from agno.run.agent import RunInput

    output = SearchResultFormat(score_field="confidence", score_precision=3, max_output_bytes=400)
    # The expected page is ranked second by the backend but does not fit the public result.
    docs.asearch_pages.return_value = docs.search_pages.return_value = RESULT.model_copy(
        update={"results": (HIT, RESULT.results[1].model_copy(update={"path": "/omitted.md"}))}
    )
    search = docs.search_tool(name="find", title="Find", description=SEARCH, search_result_format=output)
    files = PageFileSystem(knowledge=docs)
    browse = files.tool(name="read", title="Read", description=BROWSE, empty_index_message="No pages")
    tools = [search, browse]
    context = docs.context(search_result_format=output, expand_pages=False)
    assert context.search_result_format is output
    prefetched = await context.__acall__(RunInput("initial"))
    assert "First" in prefetched and "2 ranked result(s) omitted" in prefetched

    def model(query):
        return ScriptedModel(
            [
                ModelResponse(
                    role="assistant",
                    tool_calls=[
                        {
                            "id": "s",
                            "type": "function",
                            "function": {"name": "find", "arguments": json.dumps({"query": query})},
                        },
                        {
                            "id": "f",
                            "type": "function",
                            "function": {"name": "read", "arguments": '{"command":"ls /"}'},
                        },
                    ],
                ),
                ModelResponse(role="assistant", content="Done"),
            ]
        )

    agent = Agent(model=model("agent"), tools=tools, telemetry=False)
    team = Team(model=model("team"), members=[agent], tools=tools, telemetry=False)
    a = agent.run("Search")
    b = await team.arun("Search")
    direct = search.invoke(**ARGS)
    assert direct == await search.ainvoke(**ARGS)
    payload = direct.structured_content
    assert payload["partial"] and payload["truncated"] and payload["omitted_count"] == 2
    assert len(payload["results"]) == 1 and payload["results"][0]["confidence"] == 0.812
    for run in (a, b):
        assert json.loads(run.tools[0].result) == payload
        assert run.tools[1].tool_call_error and run.tools[1].result == "No pages"

    server = build_mcp_server(AgentOS(agents=[agent], teams=[team], mcp=MCPConfig(tools=tools, default_tools=False)))
    async with Client(server) as client:
        catalog = {item.name: item for item in await client.list_tools()}
        assert catalog["find"].title == "Find" and catalog["find"].description == SEARCH
        assert catalog["read"].title == "Read" and catalog["read"].description == BROWSE
        check_bounds(catalog["find"].input_schema["properties"])
        assert "confidence" in catalog["find"].output_schema["properties"]["results"]["items"]["required"]
        assert (await client.call_tool("find", ARGS)).structured_content == payload
        assert (await client.call_tool("read", {"command": "ls /"}, raise_on_error=False)).is_error

    docs.asearch_pages.reset_mock()
    report = await SearchEval(search=search, cases=[SearchCase("rank", ["/omitted"])], match_on="path").arun()
    docs.asearch_pages.assert_awaited_once_with("rank", alternatives=None, max_output_bytes=32000)
    row = report.results[0]
    assert row.error is None and row.first_rank is None and row.ranked == ["/guide"]
    assert [ref.query for ref in a.references] == ["agent"]
    assert [ref.query for ref in b.references] == ["team"]
    assert [ref["content"] for ref in b.references[0].references] == ["First"]


@pytest.mark.parametrize("transport", ["chat", "mcp", "shared"])
async def test_run_bound_page_search_cannot_append_references_from_python_or_eval(docs, transport):
    from agno.eval import SearchCase, SearchEval
    from agno.exceptions import AgnoError

    output = RunOutput()
    (search,) = docs.get_tools(page_results=True, transport=transport, run_response=output)
    with pytest.raises(AgnoError, match="bound to a run"):
        search.invoke(query="new")
    with pytest.raises(AgnoError, match="bound to a run"):
        await search.ainvoke(query="new")
    result = await SearchEval(search=search, cases=[SearchCase("new", ["guide"])]).arun()
    assert result.results[0].error == "AgnoError"
    assert output.references is None
    docs.search_pages.assert_not_called()
    docs.asearch_pages.assert_not_called()


@pytest.mark.parametrize("source", ["context", "filesystem"])
@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("as_team", [False, True])
async def test_grounding_pins_live_page_reads(docs, source, use_async, as_team):
    from agno.knowledge.page import PageChanged
    from agno.scorer import CitationScorer, GroundednessScorer

    answer = "First. [1](https://example.org/guide)\n\nSources: [Guide](https://example.org/guide)"
    responses = [ModelResponse(role="assistant", content=answer)]
    if source == "context":
        options = {"context": docs.context(expand_pages=False)}
    else:
        docs.list_pages.return_value = PageList.model_construct(pages=(SimpleNamespace(path="/guide.md"),))
        docs.read_page = Mock(return_value=SimpleNamespace(text="First", revision="r1", next_offset=None))
        options = {"tools": [PageFileSystem(knowledge=docs).tool(name="browse")]}
        responses.insert(
            0,
            ModelResponse(
                role="assistant",
                tool_calls=[
                    {
                        "id": "read",
                        "type": "function",
                        "function": {"name": "browse", "arguments": '{"command":"cat /guide"}'},
                    }
                ],
            ),
        )
    model = ScriptedModel(responses)
    runner = (
        Team(members=[Agent(name="member", model=ScriptedModel([]))], model=model, telemetry=False, **options)
        if as_team
        else Agent(model=model, telemetry=False, **options)
    )
    run = await runner.arun("guide") if use_async else runner.run("guide")
    assert run.content == answer
    if source == "filesystem":
        assert "First" in run.tools[0].result and not run.tools[0].tool_call_error
    assert "_page_revisions" not in run.to_dict()
    docs.aread_page = AsyncMock(return_value=SimpleNamespace(revision="r2"))
    docs.aread_full_page = AsyncMock(side_effect=PageChanged())
    scorer = GroundednessScorer("openai:test", knowledge=docs, citations=CitationScorer("https://example.org"))
    scorer._evaluator = SimpleNamespace(arun=AsyncMock())
    with pytest.raises(RuntimeError, match="PageChanged"):
        await scorer.ascore(run)
    docs.aread_page.assert_not_called()
    docs.aread_full_page.assert_awaited_once_with("/guide.md", revision="r1", max_chars=72000)
    scorer._evaluator.arun.assert_not_awaited()


@pytest.fixture
def page_run(docs):
    from agno.knowledge.page.context import _observations
    from agno.run.base import RunContext
    from agno.scorer import CitationScorer, GroundednessScorer
    from agno.scorer.judge import BinaryJudgeResponse

    docs.aread_page = AsyncMock(return_value=SimpleNamespace(revision="latest"))
    docs.aread_full_page = AsyncMock(return_value="Agent(tool_call_limit=3)")
    scorer = GroundednessScorer("openai:test", knowledge=docs, citations=CitationScorer("https://example.org"))
    verdict = BinaryJudgeResponse(passed=True, reason="supported")
    scorer._evaluator = SimpleNamespace(arun=AsyncMock(return_value=SimpleNamespace(content=verdict)))
    run = RunOutput(run_id="run")
    context = RunContext(run_id="run", session_id="s")
    context._bind_references(run)
    kit = PageFileSystem(knowledge=docs).tool()

    async def browse(command, async_mode):
        if async_mode:
            return await kit.async_functions["query_pages"].entrypoint(command, run_context=context)
        return kit.functions["query_pages"].entrypoint(command, run_context=context)

    async def score(path):
        url = "https://example.org" + path
        run.content = f"Use tool_call_limit. [1]({url})\n\nSources: [Example]({url})"
        return await scorer.ascore(run)

    scope = {}
    token = _observations.set(scope)
    try:
        yield run, context, scope, browse, score, scorer._evaluator.arun
    finally:
        _observations.reset(token)


@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("dense", [False, True])
async def test_grounding_after_broad_filesystem_scan(docs, page_run, async_mode, dense):
    run, context, scope, browse, score, judge = page_run
    target = "/examples/agents/tools/tool-call-limit"
    pages = tuple(
        SimpleNamespace(path=f"/agents/{i:03}.md", content_id=str(i), revision="r1", filesystem_version=1)
        for i in range(300)
    )
    docs.list_pages.return_value = PageList.model_construct(pages=pages)

    def read(path, **kwargs):
        if path == target + ".md":
            return SimpleNamespace(text="Agent(tool_call_limit=3)", revision="example", next_offset=None)
        text = "tool_call_limit" if dense or path == "/agents/299.md" else "unrelated"
        return SimpleNamespace(text=text, revision=kwargs.get("revision") or "r2", next_offset=None)

    docs.read_page = Mock(side_effect=read)
    scan = await browse('rg -C 3 "tool_call_limit" /', async_mode)
    assert "/agents/299.md" in scan.content
    assert docs.read_page.call_count == 300
    assert scope["run"].revisions == run._page_revisions
    assert len(run._page_revisions) == (300 if dense else 1)
    assert run._page_revisions["/agents/299"] == {"r1"}
    with pytest.raises(RuntimeError, match="unobserved revision"):
        await score(target)
    judge.assert_not_awaited()

    for _ in range(2):
        assert "Agent(tool_call_limit=3)" in (await browse(f"cat {target}.md", async_mode)).content
    assert (await score(target)).passed
    docs.aread_full_page.assert_awaited_once_with(target + ".md", revision="example", max_chars=72000)
    docs.aread_page.assert_not_awaited()
    assert "_page_revisions" not in run.to_dict()

    # The final match was shown at r1, even if hundreds of earlier pages also matched.
    assert "tool_call_limit" in (await browse("cat /agents/299.md", async_mode)).content
    with pytest.raises(RuntimeError, match="conflicting revision"):
        await score("/agents/299")
    assert scope["run"].revisions == run._page_revisions
    assert run._page_revisions["/agents/299"] == {"r1", "r2"}
    assert docs.aread_full_page.await_count == judge.await_count == 1


@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("tracking", ["live", "observation"])
@pytest.mark.parametrize("failure", ["unavailable", "exception", "empty", "no_matches"])
async def test_failed_or_empty_filesystem_cannot_pin_latest(docs, page_run, async_mode, tracking, failure):
    from agno.knowledge.page.context import _observations

    run, context, scope, browse, score, judge = page_run
    if tracking == "observation":
        context._reference_target = None
    else:
        _observations.set(None)
    if failure == "unavailable":
        docs.list_pages.side_effect = PageError()
    elif failure == "exception":
        docs.list_pages.side_effect = RuntimeError("offline")
    elif failure == "no_matches":
        docs.list_pages.return_value = PageList.model_construct(pages=(SimpleNamespace(path="/guide.md"),))
    result = await browse("rg missing /", async_mode)
    assert result.is_error == (failure != "no_matches")
    with pytest.raises(RuntimeError, match="unobserved revision"):
        await score("/guide")
    docs.aread_page.assert_not_awaited()
    docs.aread_full_page.assert_not_awaited()
    judge.assert_not_awaited()


@pytest.mark.parametrize("oversize_first", [False, True])
async def test_revision_budget_cannot_forget_a_conflict(docs, page_run, monkeypatch, oversize_first):
    import agno.knowledge.page.context as context_module

    run, context, scope, browse, score, judge = page_run
    monkeypatch.setattr(context_module, "_MAX_REVISION_BYTES", 1024)
    docs.list_pages.return_value = PageList.model_construct(pages=(SimpleNamespace(path="/guide.md"),))
    revisions = ["x" * 1025, "r2"] if oversize_first else ["r1", "x" * 1025]
    docs.read_page = Mock(
        side_effect=[
            SimpleNamespace(text="body", revision=revision, next_offset=None)
            for revision in ("known", *revisions, "r3")
        ]
    )
    await browse("cat /known", False)
    for _ in range(3):
        assert "body" in (await browse("cat /guide", True)).content
    with pytest.raises(RuntimeError, match="revision.*budget"):
        await score("/guide")
    assert scope["run"].revisions == run._page_revisions == {"/known": {"known"}}
    docs.aread_page.assert_not_awaited()
    docs.aread_full_page.assert_not_awaited()
    judge.assert_not_awaited()
    assert (await score("/known")).passed
    docs.aread_full_page.assert_awaited_once_with("/known.md", revision="known", max_chars=72000)


@pytest.mark.parametrize("async_mode", [False, True])
async def test_failed_structured_page_read_cannot_pin_latest(docs, page_run, async_mode):
    run, context, scope, browse, score, judge = page_run
    reader = docs.read_tool()
    if async_mode:
        docs.aread_page.side_effect = PageNotFound()
        result = await reader.async_functions["read_page"].entrypoint("/guide", run_context=context)
        docs.aread_page.reset_mock(side_effect=True)
    else:
        result = reader.functions["read_page"].entrypoint("/guide", run_context=context)
    assert result.is_error
    with pytest.raises(RuntimeError, match="unobserved revision"):
        await score("/guide")
    docs.aread_page.assert_not_awaited()
    docs.aread_full_page.assert_not_awaited()
    judge.assert_not_awaited()
