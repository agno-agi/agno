"""Analyze a local MP4 or pass a YouTube URL directly to Gemini."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Video
from agno.models.google import Gemini

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--youtube", help="Public YouTube video URL")
    args = parser.parse_args()

    if args.youtube:
        video = Video(url=args.youtube)
    else:
        sample = (
            Path(__file__).resolve().parents[3]
            / "07_knowledge/testing_resources/agno_description.mp4"
        )
        video = Video(content=sample.read_bytes(), format="mp4", mime_type="video/mp4")

    agent = Agent(name="Video Analyst", model=Gemini(id="gemini-3.7-flash"))
    agent.print_response(
        "Describe the first three scenes with timestamps. Quote any visible titles.",
        videos=[video],
        stream=True,
    )
