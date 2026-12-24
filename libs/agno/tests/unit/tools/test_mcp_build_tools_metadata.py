"""Regression for #12087: MCPTools.build_tools() must forward the server's
display title and behavior annotations to the local Function registry.
"""

from unittest.mock import AsyncMock

import pytest
from mcp.types import ListToolsResult, Tool, ToolAnnotations

from agno.tools.mcp import MCPTools


def _mcp_tool(name: str, title: str | None = None, annotations: ToolAnnotations | None = None) -> Tool:
    kwargs = {"name": name, "input_schema": {"type": "object", "properties": {}}}
    if title is not None:
        kwargs["title"] = title
    if annotations is not None:
        kwargs["annotations"] = annotations
    return Tool(**kwargs)


@pytest.mark.asyncio
async def test_build_tools_forwards_title_and_annotations():
    tool = _mcp_tool(
        "lookup",
        title="Look up a shipment",
        annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True),
    )
    session = AsyncMock()
    session.list_tools.return_value = ListToolsResult(tools=[tool])
    toolkit = MCPTools(session=session)

    await toolkit.build_tools()

    local = toolkit.functions["lookup"]
    assert local.title == "Look up a shipment"
    assert local.annotations == {"readOnlyHint": True, "idempotentHint": True}


@pytest.mark.asyncio
async def test_build_tools_leaves_metadata_unset_when_server_omits_it():
    tool = _mcp_tool("plain")
    session = AsyncMock()
    session.list_tools.return_value = ListToolsResult(tools=[tool])
    toolkit = MCPTools(session=session)

    await toolkit.build_tools()

    local = toolkit.functions["plain"]
    assert local.title is None
    assert local.annotations is None
