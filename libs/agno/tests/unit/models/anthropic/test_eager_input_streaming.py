"""Unit tests for Anthropic Claude ``eager_input_streaming`` opt-in support."""

from contextlib import asynccontextmanager, contextmanager
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest

pytest.importorskip("anthropic")

from agno.models.anthropic.claude import Claude
from agno.models.message import Message
from agno.models.vertexai.claude import Claude as VertexAIClaude


def _client_tool(name: str = "save_document", strict: bool = False) -> Dict[str, Any]:
    func: Dict[str, Any] = {
        "name": name,
        "description": "Save a document.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Document title"},
                "content": {"type": "string", "description": "Document content"},
            },
            "required": ["title", "content"],
        },
    }
    if strict:
        func["strict"] = True
    return {"type": "function", "function": func}


def _server_tool() -> Dict[str, Any]:
    return {"type": "web_search_20250305", "name": "web_search"}


def _mcp_toolset() -> Dict[str, Any]:
    return {"type": "mcp_toolset", "mcp_server_name": "docs"}


def _stub_response() -> SimpleNamespace:
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text="ok", citations=None)],
        stop_reason="end_turn",
        usage=SimpleNamespace(
            input_tokens=1,
            output_tokens=1,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            server_tool_use=None,
            service_tier=None,
        ),
        id="msg_1",
        model="claude-sonnet-5-5",
        role="assistant",
    )


def _mock_sync_client(monkeypatch: pytest.MonkeyPatch, model: Claude) -> Dict[str, List[Dict[str, Any]]]:
    calls: Dict[str, List[Dict[str, Any]]] = {
        "messages.create": [],
        "messages.stream": [],
        "beta.messages.create": [],
        "beta.messages.stream": [],
    }

    def make_create(key: str):
        def _create(**kwargs: Any) -> SimpleNamespace:
            calls[key].append(kwargs)
            return _stub_response()

        return _create

    def make_stream(key: str):
        @contextmanager
        def _stream(**kwargs: Any):
            calls[key].append(kwargs)
            yield iter([])

        return _stream

    client = MagicMock()
    client.messages.create = make_create("messages.create")
    client.messages.stream = make_stream("messages.stream")
    client.beta.messages.create = make_create("beta.messages.create")
    client.beta.messages.stream = make_stream("beta.messages.stream")
    monkeypatch.setattr(model, "get_client", lambda: client)
    return calls


def _mock_async_client(monkeypatch: pytest.MonkeyPatch, model: Claude) -> Dict[str, List[Dict[str, Any]]]:
    calls: Dict[str, List[Dict[str, Any]]] = {
        "messages.create": [],
        "messages.stream": [],
        "beta.messages.create": [],
        "beta.messages.stream": [],
    }

    def make_create(key: str):
        async def _create(**kwargs: Any) -> SimpleNamespace:
            calls[key].append(kwargs)
            return _stub_response()

        return _create

    def make_stream(key: str):
        @asynccontextmanager
        async def _stream(**kwargs: Any):
            calls[key].append(kwargs)

            async def _empty_iter():
                if False:
                    yield None

            yield _empty_iter()

        return _stream

    client = MagicMock()
    client.messages.create = make_create("messages.create")
    client.messages.stream = make_stream("messages.stream")
    client.beta.messages.create = make_create("beta.messages.create")
    client.beta.messages.stream = make_stream("beta.messages.stream")
    monkeypatch.setattr(model, "get_async_client", lambda: client)
    return calls


def test_default_is_false_and_subclasses_inherit_false() -> None:
    assert Claude().eager_input_streaming is False
    assert VertexAIClaude().eager_input_streaming is False

    boto3 = pytest.importorskip("boto3")
    assert boto3 is not None
    from agno.models.aws.claude import Claude as AwsClaude

    assert AwsClaude().eager_input_streaming is False


def test_to_dict_includes_eager_input_streaming() -> None:
    assert Claude().to_dict()["eager_input_streaming"] is False
    assert Claude(eager_input_streaming=True).to_dict()["eager_input_streaming"] is True


def test_invoke_stream_disabled_by_default_omits_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Claude(id="claude-haiku-5-5")
    calls = _mock_sync_client(monkeypatch, model)

    list(
        model.invoke_stream(
            messages=[Message(role="user", content="hi")],
            assistant_message=Message(role="assistant"),
            tools=[_client_tool()],
        )
    )

    assert len(calls["messages.stream"]) == 1
    sent_tools = calls["messages.stream"][0]["tools"]
    assert "eager_input_streaming" not in sent_tools[0]


def test_invoke_stream_adds_flag_to_client_tools_without_beta_header(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Claude(id="claude-haiku-5-5", eager_input_streaming=True)
    calls = _mock_sync_client(monkeypatch, model)

    list(
        model.invoke_stream(
            messages=[Message(role="user", content="hi")],
            assistant_message=Message(role="assistant"),
            tools=[_client_tool("save_document"), _server_tool(), _mcp_toolset()],
        )
    )

    assert len(calls["messages.stream"]) == 1
    assert len(calls["beta.messages.stream"]) == 0
    sent_kwargs = calls["messages.stream"][0]
    assert "betas" not in sent_kwargs
    by_name = {t.get("name") or t.get("mcp_server_name"): t for t in sent_kwargs["tools"]}
    assert by_name["save_document"]["eager_input_streaming"] is True
    assert "eager_input_streaming" not in by_name["web_search"]
    assert "eager_input_streaming" not in by_name["docs"]


@pytest.mark.asyncio
async def test_ainvoke_stream_adds_flag_to_client_tools_only(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Claude(id="claude-haiku-5-5", eager_input_streaming=True)
    calls = _mock_async_client(monkeypatch, model)

    async for _ in model.ainvoke_stream(
        messages=[Message(role="user", content="hi")],
        assistant_message=Message(role="assistant"),
        tools=[_client_tool("save_document"), _server_tool()],
    ):
        pass

    assert len(calls["messages.stream"]) == 1
    assert len(calls["beta.messages.stream"]) == 0
    sent_tools = calls["messages.stream"][0]["tools"]
    assert sent_tools[0]["eager_input_streaming"] is True
    assert "eager_input_streaming" not in sent_tools[1]


def test_non_streamed_invoke_ignores_eager_input_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Claude(id="claude-haiku-5-5", eager_input_streaming=True)
    calls = _mock_sync_client(monkeypatch, model)

    model.invoke(
        messages=[Message(role="user", content="hi")],
        assistant_message=Message(role="assistant"),
        tools=[_client_tool()],
    )

    assert len(calls["messages.create"]) == 1
    sent_tools = calls["messages.create"][0]["tools"]
    assert "eager_input_streaming" not in sent_tools[0]


@pytest.mark.asyncio
async def test_non_streamed_ainvoke_ignores_eager_input_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Claude(id="claude-haiku-5-5", eager_input_streaming=True)
    calls = _mock_async_client(monkeypatch, model)

    await model.ainvoke(
        messages=[Message(role="user", content="hi")],
        assistant_message=Message(role="assistant"),
        tools=[_client_tool()],
    )

    assert len(calls["messages.create"]) == 1
    sent_tools = calls["messages.create"][0]["tools"]
    assert "eager_input_streaming" not in sent_tools[0]


def test_strict_tools_are_left_unchanged_while_non_strict_tools_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Claude(id="claude-haiku-5-5", eager_input_streaming=True)
    calls = _mock_sync_client(monkeypatch, model)

    list(
        model.invoke_stream(
            messages=[Message(role="user", content="hi")],
            assistant_message=Message(role="assistant"),
            tools=[_client_tool("save_document", strict=False), _client_tool("strict_tool", strict=True)],
        )
    )

    # strict=True routes through beta.messages.stream
    assert len(calls["beta.messages.stream"]) == 1
    by_name = {t["name"]: t for t in calls["beta.messages.stream"][0]["tools"]}
    assert by_name["save_document"]["eager_input_streaming"] is True
    assert by_name["strict_tool"]["strict"] is True
    assert "eager_input_streaming" not in by_name["strict_tool"]


def test_preserves_cache_tools_and_does_not_mutate_raw_tool_dicts(monkeypatch: pytest.MonkeyPatch) -> None:
    raw_tool: Dict[str, Any] = {
        "name": "raw_custom_tool",
        "description": "Custom Anthropic-shaped tool",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    }
    opted_out_tool: Dict[str, Any] = {
        "name": "opted_out_tool",
        "description": "Explicitly disables eager input streaming",
        "input_schema": {"type": "object", "properties": {}, "required": []},
        "eager_input_streaming": False,
    }
    model = Claude(id="claude-haiku-5-5", eager_input_streaming=True, cache_tools=True)
    calls = _mock_sync_client(monkeypatch, model)

    list(
        model.invoke_stream(
            messages=[Message(role="user", content="hi")],
            assistant_message=Message(role="assistant"),
            tools=[raw_tool, opted_out_tool],
        )
    )

    assert "eager_input_streaming" not in raw_tool, "caller-supplied tool dict must not be mutated"
    sent_tools = calls["messages.stream"][0]["tools"]
    assert sent_tools[0]["eager_input_streaming"] is True
    assert sent_tools[1]["eager_input_streaming"] is False
    assert sent_tools[-1]["cache_control"] == {"type": "ephemeral"}


def test_invoke_stream_with_skills_skips_code_execution_server_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Claude(
        id="claude-haiku-5-5",
        eager_input_streaming=True,
        skills=[{"type": "anthropic", "skill_id": "pptx", "version": "latest"}],
    )
    calls = _mock_sync_client(monkeypatch, model)

    list(
        model.invoke_stream(
            messages=[Message(role="user", content="hi")],
            assistant_message=Message(role="assistant"),
            tools=[_client_tool("save_document")],
        )
    )

    assert len(calls["beta.messages.stream"]) == 1
    by_name = {t["name"]: t for t in calls["beta.messages.stream"][0]["tools"]}
    assert by_name["save_document"]["eager_input_streaming"] is True
    assert "eager_input_streaming" not in by_name["code_execution"]


def test_invoke_stream_with_no_tools_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Claude(id="claude-haiku-5-5", eager_input_streaming=True)
    calls = _mock_sync_client(monkeypatch, model)

    list(
        model.invoke_stream(
            messages=[Message(role="user", content="hi")],
            assistant_message=Message(role="assistant"),
        )
    )

    assert len(calls["messages.stream"]) == 1
    assert "tools" not in calls["messages.stream"][0]
