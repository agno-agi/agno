"""Stream an asynchronous answer with Gemini's thinking level set to low."""

import asyncio

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(model=Gemini(id="gemini-3.1-pro-preview", thinking_level="low"))
    asyncio.run(
        agent.aprint_response(
            "A workshop has 18 attendees. Tables seat four. "
            "How many tables are needed and how many seats will be empty?",
            stream=True,
        )
    )
