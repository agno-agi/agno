"""Ask Claude whether an order at the free-shipping threshold qualifies.

The prompt contains the whole policy. Try claude_tools.py to read the project files.
"""

from pathlib import Path

from agno.agents.claude import ClaudeAgent

PROMPT = (
    "Shipping costs 8 dollars below 100 dollars and is free at or above 100 dollars. "
    "What is the shipping fee for an order of exactly 100 dollars? "
    "Answer in one sentence. Do not use tools."
)

if __name__ == "__main__":
    workspace = Path(__file__).resolve().parents[1] / "data" / "sample_project"
    agent = ClaudeAgent(
        id="claude-basic",
        model="claude-sonnet-5-5",
        cwd=str(workspace),
        tools=[],
        setting_sources=[],
        strict_mcp_config=True,
    )
    agent.print_response(PROMPT, stream=True)
