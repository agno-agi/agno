"""
UncensoredLabs Basic
====================

Cookbook example for UncensoredLabs, OpenAILike model provider.
"""

import asyncio

from agno.agent import Agent
from agno.models.uncensoredlabs import UncensoredLabs

agent = Agent(model=UncensoredLabs(id="deepseek-v4.1-flash-fast"), markdown=True)

# You can also select the provider by string:
# agent = Agent(model="uncensoredlabs:deepseek-v4.1-flash-fast", markdown=True)

if __name__ == "__main__":
    agent.print_response("Explain quantum computing in simple terms")
    agent.print_response("Explain quantum computing in simple terms", stream=True)
    asyncio.run(agent.aprint_response("Share a 2 sentence horror story"))
    asyncio.run(agent.aprint_response("Write a short poem about artificial intelligence", stream=True))
