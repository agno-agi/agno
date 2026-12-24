"""Stream a web search summary from Mistral Large with asyncio."""

import asyncio

from agno.agent import Agent
from agno.models.mistral import MistralChat
from agno.tools.websearch import WebSearchTools

agent = Agent(
    model=MistralChat(id="mistral-large-latest"),
    tools=[WebSearchTools(include_tools=["web_search"])],
    add_datetime_to_context=True,
)

if __name__ == "__main__":
    asyncio.run(
        agent.aprint_response(
            "Search for one recent rail story in France. Include the date and a link to the source.",
            stream=True,
        )
    )
