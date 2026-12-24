"""Stream Hacker News headlines from a generator tool."""

from collections.abc import Iterator

import httpx
from agno.agent import Agent
from agno.tools import tool

BASE = "https://hacker-news.firebaseio.com/v0"


@tool(show_result=True)
def headlines(agent: Agent) -> Iterator[str]:
    """Yield one title at a time, up to the configured limit."""
    limit = (agent.dependencies or {}).get("limit", 2)
    with httpx.Client(timeout=10) as client:
        response = client.get(f"{BASE}/topstories.json")
        response.raise_for_status()
        for story_id in response.json()[:limit]:
            story = client.get(f"{BASE}/item/{story_id}.json")
            story.raise_for_status()
            if item := story.json():
                yield item["title"] + "\n"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[headlines],
        dependencies={"limit": 2},
    )
    agent.print_response(
        "Get the top Hacker News headlines. What theme connects them?", stream=True
    )
