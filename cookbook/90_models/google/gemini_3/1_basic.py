"""Stream a city itinerary from Gemini using the async agent API."""

import asyncio

from agno.agent import Agent
from agno.models.google import Gemini

chat_agent = Agent(name="Chat Assistant", model=Gemini(id="gemini-3.7-flash"))

if __name__ == "__main__":
    asyncio.run(
        chat_agent.aprint_response(
            "Plan a morning in Paris with two stops within walking distance.",
            stream=True,
        )
    )
