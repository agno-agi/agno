"""Measure how long a tool takes to fetch two headlines."""

import json
from collections.abc import Callable
from time import perf_counter
from typing import Any

from agno.agent import Agent
from agno.tools import tool
from agno.tools.hackernews import HackerNewsTools


def log_duration(
    function_name: str, function_call: Callable, arguments: dict[str, Any]
):
    """Time just the tool call, including unsuccessful attempts."""
    start = perf_counter()
    try:
        return function_call(**arguments)
    finally:
        print(f"{function_name} took {perf_counter() - start:.2f} seconds")


@tool(tool_hooks=[log_duration])
def headlines(agent: Agent) -> list[str]:
    """Fetch titles using the limit supplied by the application."""
    limit = (agent.dependencies or {}).get("limit", 2)
    data = HackerNewsTools().get_top_hackernews_stories(num_stories=limit)
    return [item["title"] for item in json.loads(data)]


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra", tools=[headlines], dependencies={"limit": 2}
    )
    agent.print_response("List the latest Hacker News headlines.", stream=True)
