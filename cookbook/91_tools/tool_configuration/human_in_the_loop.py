"""Ask before a tool fetches two public headlines."""

import json

from agno.agent import Agent
from agno.exceptions import StopAgentRun
from agno.tools import FunctionCall, tool
from agno.tools.hackernews import HackerNewsTools


def confirm(fc: FunctionCall) -> None:
    """Require an explicit yes before contacting Hacker News."""
    print("Requested tool:", fc.function.name)
    answer = input("Fetch two Hacker News headlines? [y/N] ").strip().lower()
    if answer not in {"y", "yes"}:
        raise StopAgentRun("Skipped the headline lookup.")


@tool(pre_hook=confirm, stop_after_tool_call=True)
def headlines() -> str:
    """Fetch two headlines from Hacker News."""
    data = HackerNewsTools().get_top_hackernews_stories(num_stories=2)
    return "\n".join(item["title"] for item in json.loads(data))


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra", tools=[headlines], tool_choice="required"
    )
    result = agent.run("Get two Hacker News headlines.")
    result.raise_for_status()
    for call in result.tools or []:
        print(call.result)
