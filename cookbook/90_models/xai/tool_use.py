"""Ask Grok to search the web for a dated news story from France."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.xai import xAI
from agno.tools.websearch import WebSearchTools

agent = Agent(
    model=xAI(id="grok-4.5"),
    tools=[WebSearchTools(include_tools=["web_search"])],
    add_datetime_to_context=True,
)
prompt = "Search for one recent rail story in France. Include the date and a link to the source."

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()

    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=args.stream))
    else:
        agent.print_response(prompt, stream=args.stream)
