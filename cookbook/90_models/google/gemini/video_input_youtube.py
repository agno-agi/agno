"""Ask Gemini about a YouTube video by URL."""

from agno.agent import Agent
from agno.media import Video
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(model=Gemini(id="gemini-3.7-flash"))

    agent.print_response(
        "Summarize this video and give the timestamp of one key moment.",
        videos=[Video(url="https://www.youtube.com/watch?v=XinoY2LDdA0")],
    )
