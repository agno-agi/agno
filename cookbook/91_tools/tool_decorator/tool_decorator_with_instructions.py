"""Tell an agent how to present results when it uses a specific tool."""

import httpx
from agno.agent import Agent
from agno.tools import tool


@tool(
    name="fetch_hackernews_stories",
    instructions="""\
Credit Hacker News and link each headline to its discussion.
If two stories have something in common, explain the connection in one sentence.
""",
)
def headlines(num_stories: int = 2) -> str:
    """Get up to five top Hacker News stories."""
    base = "https://hacker-news.firebaseio.com/v0"
    stories = []
    with httpx.Client(timeout=10) as client:
        response = client.get(f"{base}/topstories.json")
        response.raise_for_status()
        for story_id in response.json()[: max(1, min(num_stories, 5))]:
            story = client.get(f"{base}/item/{story_id}.json")
            story.raise_for_status()
            if item := story.json():
                stories.append(
                    f"{item['title']} https://news.ycombinator.com/item?id={story_id}"
                )
    return "\n".join(stories)


if __name__ == "__main__":
    agent = Agent(model="openai:gpt-6.1-terra", tools=[headlines])
    agent.print_response("Show me the top two Hacker News stories.", stream=True)
