"""See when pre-hooks and post-hooks fire for streaming tools."""

import asyncio
from collections.abc import AsyncIterator, Iterator

import httpx
from agno.agent import Agent
from agno.tools import FunctionCall, tool

BASE = "https://hacker-news.firebaseio.com/v0"


def before(fc: FunctionCall) -> None:
    print("Before", fc.function.name)


def after(fc: FunctionCall) -> None:
    print("After", fc.function.name, "returned", type(fc.result).__name__)


@tool(pre_hook=before, post_hook=after)
def headlines(agent: Agent) -> Iterator[str]:
    """Yield Hacker News headlines up to the configured limit."""
    limit = (agent.dependencies or {}).get("limit", 2)
    with httpx.Client(timeout=10) as client:
        response = client.get(f"{BASE}/topstories.json")
        response.raise_for_status()
        for story_id in response.json()[:limit]:
            story = client.get(f"{BASE}/item/{story_id}.json")
            story.raise_for_status()
            if item := story.json():
                print("Yielding", item["title"])
                yield item["title"] + "\n"


async def before_async(fc: FunctionCall) -> None:
    print("Before", fc.function.name)


async def after_async(fc: FunctionCall) -> None:
    print("After", fc.function.name, "returned", type(fc.result).__name__)


@tool(pre_hook=before_async, post_hook=after_async)
async def async_headlines(agent: Agent) -> AsyncIterator[str]:
    """Yield Hacker News headlines asynchronously up to the configured limit."""
    limit = (agent.dependencies or {}).get("limit", 2)
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(f"{BASE}/topstories.json")
        response.raise_for_status()
        for story_id in response.json()[:limit]:
            story = await client.get(f"{BASE}/item/{story_id}.json")
            story.raise_for_status()
            if item := story.json():
                print("Yielding", item["title"])
                yield item["title"] + "\n"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        dependencies={"limit": 2},
        tools=[headlines],
    )
    async_agent = Agent(
        model="openai:gpt-6.1-terra",
        dependencies={"limit": 2},
        tools=[async_headlines],
    )
    prompt = "Call the headlines tool once and list the titles."
    agent.print_response(prompt, stream=True)
    asyncio.run(async_agent.aprint_response(prompt, stream=True))
