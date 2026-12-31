"""Review three orders and inspect the tool results behind the answer.

The bundled project contains one order below, one at and one above the
free-shipping threshold. Codex can inspect the files in read-only mode.
"""

import os
from pathlib import Path

from agno.agents.codex import CodexAgent

if __name__ == "__main__":
    agent = CodexAgent(
        id="codex-tools",
        model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
        cwd=str(Path(__file__).resolve().parents[1] / "data" / "sample_project"),
        sandbox_mode="read-only",
        approval_mode="deny_all",
        reasoning_effort="low",
    )
    result = agent.print_response(
        """\
Read shipping.py and orders.json. Explain the fee for each order,
including the exact threshold. Do not modify files or use the network.
""",
        stream=True,
    )

    # Compare the explanation with the evidence supplied by the file tools.
    for tool in result.tools or []:
        status = "failed" if tool.tool_call_error else "completed"
        print(f"{tool.tool_name} ({status}): {str(tool.result or '')[:240]}")
    if not any(tool.result and not tool.tool_call_error for tool in result.tools or []):
        raise SystemExit(
            "No successful tool result was recorded. Check file permissions."
        )
