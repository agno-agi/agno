"""Vestige Safety Kernel & Causal Proof Agent - Deterministic Pre-Execution Protection and Signed Audit Log

This example connects an Agno agent to Vestige over local stdio MCP (`vestige-mcp`).
Vestige enforces 102+ local pre-execution safety rules in Rust in under 10ms, walks causal
failure graphs across commits and decisions, inspects operator stops, and seals architectural
resolutions into a tamper-evident BLAKE3 hash-chained ledger called Strata.

Example prompts to try:
- "Start a session and inspect any unresolved failures or active project rules."
- "Trace why this failing module was modified previously before suggesting a fix."
- "Record our decision to enforce strict checksum verification in the release script."
- "Inspect recent safety gate stops and scan changed files for leaked credentials."

Run: `uv pip install agno mcp openai` and install `vestige-mcp` (`brew install samvallad33/tap/vestige`)
"""

import asyncio
from textwrap import dedent

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.mcp import MCPTools

# ---------------------------------------------------------------------------
# Agent Instructions
# ---------------------------------------------------------------------------
instructions = dedent("""\
    You are a repository engineering assistant backed by Vestige's local safety kernel and Strata causal ledger.

    - Call `session(action="start")` at the beginning of a run to load repo invariants and active rules.
    - Before modifying code protected by a past fix or debugging a test regression, call `causal_walk` to trace the root cause across commits, failures, and recorded decisions.
    - When a safety rule blocks an action, call `precedent` to inspect the BLAKE3 receipt rather than attempting shell workarounds.
    - Anchor verified architectural decisions and fixes back to files with `remember(action="save", ...)`, and retire superseded claims with `curate`.
    - Keep responses concise and grounded in observed tool output.\
""")


# ---------------------------------------------------------------------------
# Create and Run the Agent
# ---------------------------------------------------------------------------
async def run_agent(message: str) -> None:
    """Connect to the local Vestige MCP server over stdio and run a prompt."""
    async with MCPTools("vestige-mcp") as mcp_tools:
        agent = Agent(
            model=OpenAIChat(id="gpt-5.4"),
            tools=[mcp_tools],
            instructions=instructions,
            markdown=True,
        )
        await agent.aprint_response(message, stream=True)


if __name__ == "__main__":
    asyncio.run(
        run_agent(
            "Start a Vestige session, check active project rules, and explain how causal_walk prevents regressions."
        )
    )
