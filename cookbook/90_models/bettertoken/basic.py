"""
BetterToken Basic
=================

Cookbook example for `bettertoken/basic.py`.
"""

import asyncio

from agno.agent import Agent
from agno.models.bettertoken import BetterToken

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

agent = Agent(
    model=BetterToken(),
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # --- Sync ---
    agent.print_response("Write a two sentence sci-fi story", stream=True)

    # --- Async ---
    asyncio.run(agent.aprint_response("Write a two sentence sci-fi story", stream=True))
