"""Read three orders with Claude and explain which ones ship for free."""

from pathlib import Path

from agno.agents.claude import ClaudeAgent

if __name__ == "__main__":
    workspace = Path(__file__).resolve().parents[1] / "data" / "sample_project"
    agent = ClaudeAgent(
        id="claude-tools",
        model="claude-sonnet-5-5",
        cwd=str(workspace),
        allowed_tools=["Read"],
        permission_mode="dontAsk",
        tools=["Read"],
        setting_sources=[],
        strict_mcp_config=True,
    )
    result = agent.print_response(
        """\
Read shipping.py and orders.json. Explain the fee for each order,
including the exact threshold. Do not modify files or use the network.
""",
        stream=True,
    )

    for tool in result.tools or []:
        status = "failed" if tool.tool_call_error else "completed"
        print(f"{tool.tool_name} ({status}): {str(tool.result or '')[:240]}")
    if not any(tool.result and not tool.tool_call_error for tool in result.tools or []):
        raise SystemExit(
            "No successful tool result was recorded. Check file permissions."
        )
