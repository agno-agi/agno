"""Check the tool catalog and its offline starting points."""

import ast
import asyncio
import json
import re
import runpy
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "91_tools"


def test_catalog_links_to_each_guide_and_one_script():
    catalog = (TOOLS / "README.md").read_text()
    for guide in TOOLS.glob("*/README.md"):
        folder = guide.parent
        rows = [row for row in catalog.splitlines() if f"]({folder.name}/)" in row]
        assert len(rows) == 1, folder
        links = re.findall(r"\]\(([^)]+\.py)\)", rows[0])
        assert len(links) == 1, folder
        example = TOOLS / links[0]
        assert example.is_file() and folder in example.parents, example


def test_direct_invocation_needs_no_model(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    runpy.run_path(
        str(TOOLS / "building_tools/direct_invocation.py"), run_name="__main__"
    )
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == ["Sunny in London"] * 2
    assert [ast.literal_eval(line) for line in lines[2:]] == [
        {"city": "London", "celsius": 18},
        {"city": "London", "celsius": 18},
    ]


@pytest.mark.parametrize(
    ("script", "module", "flag"),
    [
        ("public_data/x_tools.py", "agno.tools.x", "--home"),
        ("productivity/notion_tools.py", "agno.tools.notion", "--add-sample"),
    ],
)
def test_help_without_optional_sdk(script, module, flag, monkeypatch, capsys):
    path = TOOLS / script
    monkeypatch.setitem(sys.modules, module, None)
    monkeypatch.setattr(sys, "argv", [str(path), "--help"])
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(path), run_name="__main__")
    assert result.value.code == 0
    assert flag in capsys.readouterr().out


@pytest.mark.parametrize(
    ("script", "module", "key"),
    [
        ("media/fal_tools.py", "agno.tools.fal", "FAL_KEY"),
        ("speech/elevenlabs_tools.py", "agno.tools.eleven_labs", "ELEVEN_LABS_API_KEY"),
    ],
)
def test_missing_key_before_provider_setup(script, module, key, monkeypatch):
    monkeypatch.delenv(key, raising=False)
    monkeypatch.setitem(sys.modules, module, None)
    with pytest.raises(SystemExit, match=key):
        runpy.run_path(str(TOOLS / script), run_name="__main__")


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("operation", ["retrieve_customer_profile", "preview_deletion"])
@pytest.mark.parametrize("customer", ["123", "456"])
def test_customer_hooks(use_async, operation, customer):
    from agno.tools.function import Function, FunctionCall

    example = runpy.run_path(str(TOOLS / "tool_hooks/tool_hook_in_toolkit.py"))
    redact = example["async_redact" if use_async else "redact"]
    function = Function(
        name=operation,
        entrypoint=example[operation],
        tool_hooks=[example["check_customer"], redact],
    )
    call = FunctionCall(function=function, arguments={"customer_id": customer})
    outcome = asyncio.run(call.aexecute()) if use_async else call.execute()
    if customer == "123":
        assert outcome.status == "failure"
        assert "protected" in outcome.error
    elif operation == "retrieve_customer_profile":
        assert json.loads(outcome.result) == {"customer_id": "456", "plan": "Basic"}
    else:
        assert outcome.result == "Preview only. No data changed for 456."


def test_trip_forms_request_a_city_and_positive_nights():
    pytest.importorskip("fastmcp")
    from types import SimpleNamespace

    server = runpy.run_path(str(TOOLS / "mcp/elicitation/pause_server.py"))
    plan_trip = server["plan_trip"]
    context = SimpleNamespace(request_state=None, input_responses={})
    departure = asyncio.run(plan_trip("Lisbon", context))
    form = departure.input_requests["origin"].params.requested_schema
    assert form["properties"]["city"]["minLength"] == 1

    context.request_state = departure.request_state
    context.input_responses = {
        "origin": SimpleNamespace(action="accept", content={"city": "Madrid"})
    }
    stay = asyncio.run(plan_trip("Lisbon", context))
    form = stay.input_requests["stay"].params.requested_schema
    assert form["properties"]["nights"]["minimum"] == 1

    context.request_state = stay.request_state
    context.input_responses = {
        "stay": SimpleNamespace(action="accept", content={"nights": 3})
    }
    assert asyncio.run(plan_trip("Lisbon", context)) == (
        "Planned 3 nights in Lisbon, flying from Madrid."
    )
    context.input_responses = {"stay": SimpleNamespace(action="decline")}
    assert "declined" in asyncio.run(plan_trip("Lisbon", context))


def test_magic_hour_preview_with_keys_never_connects(monkeypatch, capsys):
    path = TOOLS / "mcp/magic_hour.py"
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setenv("MAGIC_HOUR_API_KEY", "fixture")
    monkeypatch.setitem(sys.modules, "agno.tools.mcp", None)
    monkeypatch.setattr(sys, "argv", [str(path)])

    runpy.run_path(str(path), run_name="__main__")
    assert "Preview only" in capsys.readouterr().out


@pytest.mark.parametrize(
    "flags",
    [
        ["--project-id", "sample"],
        ["--wait-tool", "wait_for_image_project"],
        ["--wait-tool", "create_image", "--project-id", "sample"],
        ["--create-tool", "create_image", "--project-id", "sample"],
    ],
)
def test_magic_hour_rejects_ambiguous_project_actions(flags, monkeypatch):
    path = TOOLS / "mcp/magic_hour.py"
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setenv("MAGIC_HOUR_API_KEY", "fixture")
    monkeypatch.setitem(sys.modules, "agno.tools.mcp", None)
    monkeypatch.setattr(sys, "argv", [str(path), *flags])

    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(path), run_name="__main__")
    assert error.value.code == 2


def test_x402scan_requires_opt_in_and_only_lists_tools(monkeypatch, capsys):
    from types import SimpleNamespace

    path = TOOLS / "mcp/x402scan_mcp_tools.py"
    clients = []

    class Server:
        def __init__(self, transport, server_params):
            assert transport == "stdio"
            assert server_params.args == ["--offline", "--no-install", "@x402scan/mcp"]
            clients.append(self)
            self.functions = {"second": None, "first": None}
            self.closed = False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            self.closed = True

    monkeypatch.setitem(sys.modules, "agno.tools.mcp", SimpleNamespace(MCPTools=Server))
    monkeypatch.setitem(
        sys.modules, "mcp", SimpleNamespace(StdioServerParameters=SimpleNamespace)
    )
    monkeypatch.setattr(sys, "argv", [str(path)])
    runpy.run_path(str(path), run_name="__main__")
    assert "wallet" in capsys.readouterr().out
    assert not clients

    monkeypatch.setattr(sys, "argv", [str(path), "--connect"])
    runpy.run_path(str(path), run_name="__main__")
    assert capsys.readouterr().out.splitlines() == [
        "Discovered 2 tools",
        "first",
        "second",
    ]
    assert len(clients) == 1 and clients[0].closed
