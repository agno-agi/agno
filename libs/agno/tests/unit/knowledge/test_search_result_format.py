import json
from unittest.mock import AsyncMock, Mock

import pytest
from fastmcp import Client

from agno.agent import Agent
from agno.fs.errors import InvalidPathError
from agno.knowledge import Knowledge, SearchResultFormat
from agno.knowledge.page import (
    SearchHit,
    SearchResult,
    prepare_page_query,
    to_page_path,
    to_site_path,
)
from agno.os import AgentOS
from agno.os.config import MCPConfig
from agno.os.mcp import build_mcp_server
from agno.run.agent import RunOutput


@pytest.mark.parametrize(
    "storage,site",
    [
        ("/index.md", "/"),
        ("/a/index.md", "/a/index"),
        ("/foo.md.md", "/foo.md"),
        ("/sdk/1.2/café.md", "/sdk/1.2/café"),
    ],
)
def test_public_paths(storage, site):
    assert to_page_path(site) == storage
    assert to_site_path(storage) == site
    assert to_page_path("/guide/caf%C3%A9/") == "/guide/café.md"
    assert to_site_path("/caf%C3%A9.md") == "/café"


@pytest.mark.parametrize("path", ["//host", "/a//b", "/%2e%2e", "/../a", "/a%2Fb", "/a%25", "/a#b", "/a?b", "/a\\b"])
def test_invalid_site_paths(path):
    with pytest.raises((InvalidPathError, ValueError)):
        to_page_path(path)


def test_normalize_before_deduplicating_and_limiting():
    assert prepare_page_query("  First\n x   ", ["FIRST x", " ", "A" * 600, "a" * 502, " B ", "b", "c", "d"]) == (
        "First x",
        ["A" * 500, "B", "c"],
    )
    assert prepare_page_query("a" * 600, ["A" * 500]) == ("a" * 500, None)
    for value in ["", "  ", None, []]:
        with pytest.raises(ValueError):
            prepare_page_query(value)


HIT = SearchHit(
    path="/foo.md.md",
    url="https://public.example.org/manual/foo.md",
    title="Foo › Code",
    content='print("x")\n\\🙂',
    revision="r1",
    chunk_id="c",
    rank=1,
    score=0.832178,
)


def test_compact_view_does_not_mutate_rich_result():
    result = SearchResult(results=(HIT,))
    original = result.model_dump_json()
    assert SearchResultFormat().format(result) == {
        "results": [
            dict(path="/foo.md", url=HIT.url, title=HIT.title, revision="r1", content=HIT.content, score=HIT.score)
        ]
    }
    assert result.model_dump_json() == original
    root = HIT.model_copy(update={"path": "/index.md", "url": "https://public.example.org/manual/"})
    view = SearchResultFormat(strip_trailing_slash=True).format(SearchResult(results=(root,)))
    assert view["results"][0]["path"] == "/" and view["results"][0]["url"] == root.url[:-1]
    assert SearchResultFormat().format(SearchResult()) == {"results": []}


@pytest.mark.parametrize("ascii_only", [True, False])
def test_final_bytes_include_escaping_metadata_and_preexisting_omissions(ascii_only):
    result = SearchResult(
        results=(HIT, HIT.model_copy(update={"rank": 2, "content": "界" * 200})),
        partial=True,
        warnings=("alternative_unavailable",),
        truncated=True,
        omitted_count=9,
    )
    expected = SearchResultFormat().format(result)
    expected["results"].pop()
    expected["omitted_count"] = 10
    limit = len(json.dumps(expected, ensure_ascii=ascii_only).encode())
    output = SearchResultFormat(max_output_bytes=limit, ensure_ascii=ascii_only)
    assert output.format(result) == expected
    assert SearchResultFormat(max_output_bytes=limit - 1, ensure_ascii=ascii_only).format(result) == {
        **expected,
        "results": [],
        "omitted_count": 11,
    }
    assert SearchResultFormat().format(SearchResult(results=(HIT.model_copy(update={"content": "🙂" * 2100}),))) == {
        "results": [],
        "omitted_count": 1,
        "truncated": True,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [True, False])
@pytest.mark.parametrize("field", ["confidence", "score"])
async def test_compact_registered_transports(monkeypatch, async_mode, field):
    output = SearchResultFormat(
        score_field=field, score_precision=3, max_output_bytes=400, unavailable_message="Try later"
    )
    docs = Knowledge(search_result_format=output)
    docs.page_store = object()
    raw = SearchResult(
        results=(HIT, HIT.model_copy(update={"rank": 2, "content": "🙂" * 100})),
        partial=True,
        warnings=("alternative_unavailable",),
    )
    search = (AsyncMock if async_mode else Mock)(return_value=raw)
    monkeypatch.setattr(docs, "asearch_pages" if async_mode else "search_pages", search)
    options = dict(page_results=True, tool_name="find", tool_description="Find a page", async_mode=async_mode)
    response = RunOutput()
    chat = docs.get_tools(**options, run_response=response)[0]
    mcp = docs.get_tools(**options, transport="mcp")[0]
    server = build_mcp_server(AgentOS(agents=[Agent(id="docs")], mcp=MCPConfig(default_tools=False, tools=[mcp])))
    args = dict(query=" a  b ", alternatives=["A b", "x", "X"])
    shared = await docs.asearch_tool() if async_mode else docs.search_tool()
    direct = (await shared.ainvoke(**args) if async_mode else shared.invoke(**args)).structured_content
    assert direct == output.format(raw)
    assert direct["results"][0][field] == 0.832
    text = await chat.entrypoint(**args) if async_mode else chat.entrypoint(**args)
    assert text == json.dumps(direct) and len(text.encode()) <= 400
    assert len(response.references[0].references) == 1
    async with Client(server) as client:
        (tool,) = await client.list_tools()
        assert tool.annotations.read_only_hint and tool.description == "Find a page"
        assert tool.input_schema["properties"]["query"]["maxLength"] == 500
        item = tool.output_schema["properties"]["results"]["items"]
        assert set(item["required"]) == {"path", "title", "url", "revision", "content", field}
        value = await client.call_tool("find", args)
        assert value.structured_content == json.loads(value.content[0].text) == direct
        assert len(value.content[0].text.encode()) <= 400
        for bad in [{"query": " "}, {"query": "a" * 501}, {"query": "q", "alternatives": ["a"] * 4}]:
            assert (await client.call_tool("find", bad, raise_on_error=False)).is_error
        assert search.call_count == 3
        for call in search.call_args_list:
            assert call.args == ("a b",) and call.kwargs == dict(alternatives=["x"], max_output_bytes=32000)
        search.return_value = SearchResult()
        assert (await client.call_tool("find", args)).structured_content == {"results": []}
        search.side_effect = RuntimeError("private database URL")
        failed = await client.call_tool("find", args, raise_on_error=False)
        assert failed.is_error and "Try later" in failed.content[0].text and "private" not in failed.content[0].text
        error = await chat.entrypoint(**args) if async_mode else chat.entrypoint(**args)
        assert json.loads(error) == {"error": "Try later", "results": []}
        failure = await shared.ainvoke(**args) if async_mode else shared.invoke(**args)
        assert failure.is_error and failure.content == error


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_compact_chat_through_agent_tool_loop(async_mode):
    from agno.metrics import MessageMetrics
    from agno.models.response import ModelResponse
    from tests.unit.compaction.test_compaction import _RecordingModel

    docs = Knowledge()
    docs.page_store = object()
    result = SearchResult(results=(HIT,))
    search = (AsyncMock if async_mode else Mock)(return_value=result)
    if async_mode:
        docs.asearch_pages = search
    else:
        docs.search_pages = search
    output = SearchResultFormat()
    model = _RecordingModel.build()

    def reply():
        if len(model.requests) > 1:
            return ModelResponse(role="assistant", content="Done", response_usage=MessageMetrics())
        return ModelResponse(
            role="assistant",
            tool_calls=[
                {
                    "id": "find",
                    "type": "function",
                    "function": {
                        "name": "find_page",
                        "arguments": json.dumps({"query": " a  b ", "alternatives": ["A b", "X"]}),
                    },
                }
            ],
            response_usage=MessageMetrics(),
        )

    model._reply = reply
    tools = docs.get_tools(page_results=True, search_result_format=output, async_mode=async_mode, tool_name="find_page")
    agent = Agent(model=model, tools=tools, telemetry=False)
    response = await agent.arun("Find it") if async_mode else agent.run("Find it")
    assert response.content == "Done"
    search.assert_called_once_with("a b", alternatives=["X"], max_output_bytes=32000)
    (tool_message,) = [m for m in model.requests[-1] if m.role == "tool"]
    assert tool_message.content == output.dumps(output.format(result))


def test_compact_configuration_rejects_unbounded_or_ambiguous_limits():
    with pytest.raises(ValueError):
        SearchResultFormat(max_output_bytes=32_001)
    with pytest.raises(ValueError):
        SearchResultFormat(max_output_bytes=128, unavailable_message="🙂" * 15)
    docs = Knowledge()
    docs.page_store = object()
    with pytest.raises(ValueError):
        docs.get_tools(page_results=True, search_result_format=SearchResultFormat(), max_output_bytes=24_000)


@pytest.mark.parametrize("bad_path", ["/.md", "/guide/.md", "/..md", "/guide/...md"])
def test_ambiguous_site_paths_never_expand_a_different_page(bad_path):
    with pytest.raises(ValueError):
        to_site_path(bad_path)


def test_invalid_hits_never_emit_non_json_or_shift_references():
    docs = Knowledge()
    docs.page_store = object()
    invalid = [HIT.model_copy(update={"score": score}) for score in (float("nan"), float("inf"), float("-inf"))]
    invalid.append(HIT.model_copy(update={"path": "/guide/.md"}))
    good = HIT.model_copy(update={"content": "retained", "chunk_id": "retained"})
    docs.search_pages = Mock(
        return_value=SearchResult(results=(*invalid, good), partial=True, warnings=("alternative_unavailable",))
    )
    output = SearchResultFormat()
    response = RunOutput()
    chat = docs.get_tools(page_results=True, search_result_format=output, run_response=response)[0]
    data = json.loads(chat.entrypoint("a"))
    assert data["results"] == output.format(SearchResult(results=(good,)))["results"]
    assert data["partial"] and data["omitted_count"] == 4 and not data.get("truncated")
    assert data["warnings"] == ["alternative_unavailable", "invalid_hit"]
    assert [ref["content"] for ref in response.references[0].references] == ["retained"]
    bounded = SearchResultFormat(max_output_bytes=128)
    assert len(bounded.dumps(bounded.format(docs.search_pages.return_value)).encode()) <= 128


def test_query_clipping_does_not_create_an_extra_search():
    query = "x" * 499
    assert prepare_page_query(query + " more", [query, query.upper(), "other"]) == (query, ["other"])


def test_default_formats_leave_rich_page_and_document_tools_unchanged():
    docs = Knowledge()
    docs.page_store = object()
    raw = SearchResult(results=(HIT,))
    docs.search_pages = Mock(return_value=raw)

    assert docs.context().search_result_format == SearchResultFormat()
    assert docs.search_tool().invoke(query="a").structured_content == SearchResultFormat().format(raw)
    assert docs.get_tools(page_results=True)[0].entrypoint("a") == raw.model_dump_json()
    assert docs.get_tools(page_results=True, transport="mcp")[0].entrypoint("a") == raw
    assert docs.get_tools()[0].name == "search_knowledge_base"


def test_get_tools_override_replaces_the_instance_format_for_one_tool():
    docs = Knowledge(search_result_format=SearchResultFormat(score_field="confidence"))
    docs.page_store = object()
    raw = SearchResult(results=(HIT,))
    docs.search_pages = Mock(return_value=raw)
    override = SearchResultFormat(score_precision=2)
    custom = docs.get_tools(page_results=True, transport="mcp", search_result_format=override)[0]
    inherited = docs.get_tools(page_results=True, transport="mcp")[0]
    assert custom.entrypoint("a") == override.format(raw)
    assert inherited.entrypoint("a") == docs.search_result_format.format(raw)


def test_invalid_search_result_format():
    with pytest.raises(ValueError, match="search_result_format"):
        Knowledge(search_result_format={})
    docs = Knowledge(search_result_format=SearchResultFormat())
    docs.page_store = object()
    with pytest.raises(ValueError, match="search_result_format"):
        docs.search_tool(search_result_format={})
    with pytest.raises(ValueError, match="search_result_format"):
        docs.get_tools(page_results=True, max_output_bytes=24_000)
