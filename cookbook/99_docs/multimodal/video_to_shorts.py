"""Rank short clips from a local MP4 and review the proposed cuts."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Video
from pydantic import BaseModel


class Clip(BaseModel):
    start_seconds: int
    end_seconds: int
    score: int
    reason: str


class Shortlist(BaseModel):
    clips: list[Clip]


def timestamp(seconds: int) -> str:
    minutes, remainder = divmod(seconds, 60)
    return f"{minutes:02d}:{remainder:02d}"


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="A short MP4 to share with Gemini")
    video = parser.parse_args().video
    if not video.is_file() or video.suffix.lower() != ".mp4":
        parser.error("Choose a local MP4 file.")
    if not 0 < video.stat().st_size <= 10_000_000:
        parser.error("For this inline example, choose an MP4 between 1 byte and 10 MB.")

    from agno.models.google import Gemini

    editor = Agent(
        model=Gemini(id="gemini-3.5-flash"),
        output_schema=Shortlist,
        instructions="""\
Suggest up to five self-contained moments lasting 15 to 60 seconds.
Give whole-second timestamps from the start of this video and score each from 1 to 10.
Explain the hook and suggest how to frame it vertically.
""",
    )
    response = editor.run(
        "Which moments could stand alone as shorts?",
        videos=[Video(content=video.read_bytes(), mime_type="video/mp4")],
    )
    response.raise_for_status()
    if not isinstance(response.content, Shortlist):
        raise SystemExit("Gemini returned no structured shortlist.")

    candidates = []
    for clip in response.content.clips:
        duration = clip.end_seconds - clip.start_seconds
        if clip.start_seconds >= 0 and 15 <= duration <= 60 and 8 <= clip.score <= 10:
            candidates.append(clip)

    if not candidates:
        print("No clips met the duration and score requirements.")
    for clip in sorted(candidates, key=lambda item: item.score, reverse=True)[:3]:
        start = timestamp(clip.start_seconds)
        end = timestamp(clip.end_seconds)
        print(f"{start} to {end} ({clip.score}/10) {clip.reason}")
