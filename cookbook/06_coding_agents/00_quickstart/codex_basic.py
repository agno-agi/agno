"""Ask Codex whether an order at the free-shipping threshold qualifies.

The prompt contains the whole policy. Try codex_tools.py to read the project files.
"""

import os
from pathlib import Path

from agno.agents.codex import CodexAgent

PROMPT = (
    "Shipping costs 8 dollars below 100 dollars and is free at or above 100 dollars. "
    "What is the shipping fee for an order of exactly 100 dollars? "
    "Answer in one sentence. Do not use tools."
)

if __name__ == "__main__":
    workspace = Path(__file__).resolve().parents[1] / "data" / "sample_project"
    agent = CodexAgent(
        id="codex-basic",
        model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
        cwd=str(workspace),
        sandbox_mode="read-only",
        approval_mode="deny_all",
        reasoning_effort="low",
    )
    agent.print_response(PROMPT, stream=True)
