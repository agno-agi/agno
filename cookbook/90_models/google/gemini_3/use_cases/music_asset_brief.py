"""Analyze your own recording and artwork to produce a structured release brief."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Audio, Image
from agno.models.google import Gemini
from agno.tools.websearch import WebSearchTools
from pydantic import BaseModel


class TrackBrief(BaseModel):
    track_name: str
    artist: str
    genre: str
    mood: str
    tempo_estimate: str
    visual_style: str
    target_audience: str
    marketing_angles: list[str]
    comparable_artists: list[str]
    summary: str


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("track", type=Path, help="Your MP3 recording")
    parser.add_argument("artwork", type=Path, help="Your cover image")
    parser.add_argument(
        "--research",
        action="store_true",
        help="Allow public web searches for comparable artists",
    )
    args = parser.parse_args()
    if not args.track.is_file() or not args.artwork.is_file():
        parser.error("Choose an existing recording and cover image.")

    agent = Agent(
        name="Music Analyst",
        model=Gemini(id="gemini-3.5-flash"),
        instructions="""\
Describe the recording's genre, mood and approximate tempo without reproducing lyrics.
Connect the cover's colors and visual style to the proposed audience.
Use unknown for missing titles and artists. If search is available, compare public artist profiles.
""",
        output_schema=TrackBrief,
        tools=[WebSearchTools()] if args.research else [],
    )
    run = agent.run(
        "Prepare a release brief from this track and cover.",
        audio=[
            Audio(content=args.track.read_bytes(), format="mp3", mime_type="audio/mpeg")
        ],
        images=[Image(filepath=args.artwork)],
    )
    run.raise_for_status()
    if not isinstance(run.content, TrackBrief):
        raise RuntimeError("Expected a structured release brief.")
    print(run.content.model_dump_json(indent=2))
