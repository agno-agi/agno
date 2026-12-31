"""Confirm a news lookup and reuse the result on a second approved call."""

import json
from collections.abc import Callable
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool
from agno.tools.hackernews import HackerNewsTools


def log_lookup(function_name: str, function_call: Callable, arguments: dict) -> str:
    print("Calling", function_name)
    return function_call(**arguments)


def build_agent(cache_dir: str) -> Agent:
    news = HackerNewsTools(enable_get_user_details=False)

    @tool(
        name="fetch_headlines",
        description="Read the top two Hacker News headlines.",
        requires_confirmation=True,
        tool_hooks=[log_lookup],
        cache_results=True,
        cache_dir=cache_dir,
        cache_ttl=3600,
    )
    def read_news() -> str:
        print("Fetching stories from Hacker News")
        response = news.get_top_hackernews_stories(num_stories=2)
        if response.startswith("Error"):
            raise RuntimeError("Could not read Hacker News.")
        stories = json.loads(response)
        return "\n".join(story["title"] for story in stories) or "No stories found."

    return Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[read_news],
        instructions="""\
Use fetch_headlines once. Return the titles exactly as received.
If the reader declines, end the request.
Do not invent headlines.
""",
    )


if __name__ == "__main__":
    with TemporaryDirectory() as cache:
        agent = build_agent(cache)
        for attempt in (1, 2):
            print("Request", attempt)
            run = agent.run("Read the top two headlines.")
            declined = False
            while run.is_paused:
                for request in run.active_requirements:
                    if request.needs_confirmation:
                        if (
                            input("Allow fetch_headlines? [y/N] ").strip().lower()
                            == "y"
                        ):
                            request.confirm()
                        else:
                            declined = True
                            request.reject("Lookup declined. End the request.")
                run = agent.continue_run(
                    run_id=run.run_id,
                    session_id=run.session_id,
                    requirements=run.requirements,
                )
            run.raise_for_status()
            print(run.content)
            if declined:
                break
