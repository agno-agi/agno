"""Find a key moment in a video from MP4 bytes."""

from pathlib import Path

from agno.agent import Agent
from agno.media import Video
from agno.models.google import Gemini

if __name__ == "__main__":
    cookbook = Path(__file__).resolve().parents[3]
    video_path = cookbook / "11_knowledge/testing_resources/agno_description.mp4"

    agent = Agent(model=Gemini(id="gemini-3.7-flash"))

    agent.print_response(
        "Summarize this video and give the timestamp of one key moment.",
        videos=[
            Video(content=video_path.read_bytes(), format="mp4", mime_type="video/mp4")
        ],
    )
