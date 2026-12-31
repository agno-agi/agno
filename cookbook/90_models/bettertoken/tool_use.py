"""
BetterToken Tool Use
====================

Cookbook example for `bettertoken/tool_use.py`.
"""

import asyncio

from agno.agent import Agent
from agno.models.bettertoken import BetterToken
from agno.tools.websearch import WebSearchTools

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

agent = Agent(
    model=BetterToken(),
    tools=[WebSearchTools()],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # --- Sync ---
    agent.print_response("What is happening in AI research today?", stream=True)

    # --- Async ---
    asyncio.run(
        agent.aprint_response("What is happening in AI research today?", stream=True)
    )
