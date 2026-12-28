"""
SpicyAPI Basic
==============

Run a minimal SpicyAPI agent with the default `deepseek/v4.1-flash/chat` model.
Set `SPICY_API_KEY` before running.
"""

from agno.agent import Agent
from agno.models.spicyapi import SpicyAPI

# Or use string shorthand:
# agent = Agent(model="spicyapi:deepseek/v4.1-flash/chat", markdown=True)
agent = Agent(model=SpicyAPI(id="deepseek/v4.1-flash/chat"), markdown=True)

if __name__ == "__main__":
    agent.print_response(
        "Explain idempotency keys in HTTP APIs in two sentences.", stream=True
    )
