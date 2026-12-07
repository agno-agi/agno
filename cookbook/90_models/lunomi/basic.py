"""
Lunomi Basic
============

The minimal Lunomi agent, run four ways: sync, sync + streaming, async, and
async + streaming. Start here to confirm your `LUNOMI_API_KEY` works.

Get an API key:
    Sign in at https://lunomi.io/keys, create an API key, and export it:

        export LUNOMI_API_KEY=***
"""

import asyncio

from agno.agent import Agent
from agno.models.lunomi import Lunomi

# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------

agent = Agent(model=Lunomi(id="deepseek-v4.1-flash-uncensored"), markdown=True)

# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # --- Sync ---
    agent.print_response("Share a 2 sentence horror story.")

    # --- Sync + Streaming ---
    agent.print_response("Share a 2 sentence horror story.", stream=True)

    # --- Async ---
    asyncio.run(agent.aprint_response("Share a 2 sentence horror story."))

    # --- Async + Streaming ---
    asyncio.run(agent.aprint_response("Share a 2 sentence horror story.", stream=True))
