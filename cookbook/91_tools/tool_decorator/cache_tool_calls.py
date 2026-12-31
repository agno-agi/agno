"""Compare two requests that share a short-lived tool result cache."""

import json
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools import tool
from agno.tools.hackernews import HackerNewsTools

if __name__ == "__main__":
    with TemporaryDirectory() as directory:

        @tool(
            stop_after_tool_call=True,
            cache_results=True,
            cache_dir=directory,
            cache_ttl=60,
        )
        def headlines() -> str:
            """Get two Hacker News headlines."""
            print("Fetching headlines from Hacker News")
            data = HackerNewsTools().get_top_hackernews_stories(num_stories=2)
            return "\n".join(item["title"] for item in json.loads(data))

        agent = Agent(
            model="openai:gpt-6.1-terra", tools=[headlines], tool_choice="required"
        )
        for attempt in (1, 2):
            print("Request", attempt)
            result = agent.run("Get two Hacker News headlines.")
            result.raise_for_status()
            print(result.content)
