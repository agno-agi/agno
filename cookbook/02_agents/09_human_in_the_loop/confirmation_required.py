"""Choose whether to fetch two Hacker News headlines."""

import httpx
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@tool(requires_confirmation=True)
def get_top_hackernews_stories(num_stories: int) -> str:
    """Read up to three current Hacker News headlines."""
    base = "https://hacker-news.firebaseio.com/v0"
    with httpx.Client(timeout=10) as client:
        response = client.get(f"{base}/topstories.json")
        response.raise_for_status()
        titles = []
        for story_id in response.json()[: max(0, min(num_stories, 3))]:
            story = client.get(f"{base}/item/{story_id}.json")
            story.raise_for_status()
            if item := story.json():
                titles.append(item["title"])
    return "\n".join(titles) or "No stories available."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[get_top_hackernews_stories],
        instructions="""\
Use get_top_hackernews_stories for the lookup.
If the reader declines, explain that the stories were not fetched.
""",
    )
    run = agent.run("Fetch the top two Hacker News stories.")
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_confirmation and request.tool_execution:
                call = request.tool_execution
                print(call.tool_name, call.tool_args)
                if input("Allow this call? [y/N] ").strip().lower() == "y":
                    request.confirm()
                else:
                    request.reject("The user declined this call. Do not retry it.")

        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )

    run.raise_for_status()
    print(run.content)
