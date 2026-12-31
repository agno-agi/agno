"""Stream a web search answer through OpenRouter Chat Completions."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.run.agent import RunContentEvent, RunErrorEvent


def _show(event: object) -> None:
    if isinstance(event, RunErrorEvent):
        raise RuntimeError(event.content)
    if isinstance(event, RunContentEvent) and event.content:
        print(event.content, end="", flush=True)


async def _stream(agent: Agent, prompt: str) -> None:
    async for event in agent.arun(prompt, stream=True):
        _show(event)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async", dest="use_async", action="store_true", help="Use the async client."
    )
    args = parser.parse_args()

    from agno.models.openrouter import OpenRouter
    from agno.tools.websearch import WebSearchTools

    agent = Agent(model=OpenRouter(id="openai/gpt-5.6-luna"), tools=[WebSearchTools()])
    prompt = (
        "Search the web for two recent news stories from France and cite both sources."
    )
    if args.use_async:
        asyncio.run(_stream(agent, prompt))
    else:
        for event in agent.run(prompt, stream=True):
            _show(event)
    print()
