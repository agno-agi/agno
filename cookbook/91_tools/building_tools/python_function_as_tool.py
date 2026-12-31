"""Give an agent a Python function that fetches up to five Hacker News headlines."""

import httpx
from agno.agent import Agent


def get_top_hackernews_stories(num_stories: int = 5) -> str:
    """Return the requested number of top stories, up to five."""
    base = "https://hacker-news.firebaseio.com/v0"
    with httpx.Client(timeout=10) as client:
        response = client.get(f"{base}/topstories.json")
        response.raise_for_status()
        headlines = []
        for story_id in response.json()[: max(0, min(num_stories, 5))]:
            story = client.get(f"{base}/item/{story_id}.json")
            story.raise_for_status()
            if item := story.json():
                headlines.append(
                    f"{item['title']} https://news.ycombinator.com/item?id={story_id}"
                )
    return "\n".join(headlines) or "No headlines available."


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[get_top_hackernews_stories],
    instructions="""\
Use the headlines tool once. Give a short summary of each title.
Keep the discussion links. Say when a lookup fails.
""",
)

if __name__ == "__main__":
    agent.print_response("Summarize the top five Hacker News headlines.", stream=True)
