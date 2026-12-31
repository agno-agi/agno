"""Stream a web search summary from Mistral using asyncio."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", default="mistral-large-latest", help="Mistral model ID"
    )
    args = parser.parse_args()

    from agno.models.mistral import MistralChat
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=MistralChat(id=args.model),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    asyncio.run(
        agent.aprint_response(
            "Search for one recent rail story in France. Include the date and a link to the source.",
            stream=True,
        )
    )
