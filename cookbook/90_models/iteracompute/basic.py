"""
IteraCompute Basic
==================

Run an Agno Agent backed by IteraCompute (sync, streaming, and async).
Export `ITERACOMPUTE_API_KEY` before running.
"""

import asyncio

from agno.agent import Agent
from agno.models.iteracompute import IteraCompute

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

agent = Agent(
    model=IteraCompute(id="deepseek/deepseek-v4.1-flash"),
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response("Share a 2 sentence horror story.")
    agent.print_response("Share a 2 sentence horror story.", stream=True)
    asyncio.run(agent.aprint_response("Share a 2 sentence horror story."))
