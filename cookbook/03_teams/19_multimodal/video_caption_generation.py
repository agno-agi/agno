"""Let two team members transcribe and caption a video in sequence."""

import argparse
import math
from functools import partialmethod
from os import getenv
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile, TemporaryDirectory

from agno.agent import Agent
from agno.team import Team
from agno.tools import tool


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", nargs="?", type=Path, help="Path to a short MP4.")
    args = parser.parse_args()
    video = args.video or (
        Path(__file__).resolve().parents[2] / "11_knowledge/assets/agno_description.mp4"
    )
    video = video.resolve()
    if (
        not video.is_file()
        or video.stat().st_size == 0
        or video.suffix.lower() != ".mp4"
    ):
        parser.error("Provide a nonempty MP4 file.")

    from agno.tools.moviepy_video import MoviePyVideoTools
    from moviepy import VideoFileClip  # type: ignore[import-untyped]
    from openai import OpenAI

    # Use Pillow's default font unless a local font file is supplied.
    class CaptionTools(MoviePyVideoTools):
        create_caption_clips = partialmethod(
            MoviePyVideoTools.create_caption_clips, font=getenv("CAPTION_FONT_PATH")
        )

    tools = CaptionTools()

    with TemporaryDirectory() as folder:
        audio = Path(folder) / "speech.mp3"
        srt = Path(folder) / "captions.srt"
        output = Path(folder) / "video.mp4"

        @tool(stop_after_tool_call=True)
        def transcribe_video() -> str:
            """Transcribe the selected video into a timed subtitle file."""
            if srt.exists():
                return "Subtitles are ready."
            with VideoFileClip(str(video)) as clip:
                if clip.audio is None:
                    raise ValueError("The video has no audio track.")
                clip.audio.write_audiofile(str(audio), logger=None)
            # Request segment timestamps directly. Plain text has no cue times.
            with OpenAI() as client, audio.open("rb") as source:
                subtitles = client.audio.transcriptions.create(
                    model="whisper-1", file=source, response_format="srt"
                )
            subtitles = subtitles.replace("\r\n", "\n")
            words = tools.parse_srt(subtitles)
            if not words or any(
                not math.isfinite(word["end"]) or not 0 <= word["start"] < word["end"]
                for word in words
            ):
                raise ValueError("Expected timestamped SRT subtitles.")
            saved = tools.create_srt(subtitles, str(srt))
            if saved != str(srt):
                raise RuntimeError(saved)
            return "Subtitles are ready."

        @tool(stop_after_tool_call=True)
        def render_captions() -> str:
            """Embed the prepared captions in a copy of the video."""
            if not srt.is_file():
                return "Transcribe the video first."
            saved = tools.embed_captions(str(video), str(srt), str(output))
            if saved != str(output):
                raise RuntimeError(saved)
            return "The captioned video is ready."

        transcriber = Agent(
            name="Transcriber",
            model="openai:gpt-6.1-terra",
            tools=[transcribe_video],
            tool_choice="required",
            tool_call_limit=1,
        )
        renderer = Agent(
            name="Renderer",
            model="openai:gpt-6.1-terra",
            tools=[render_captions],
            tool_choice="required",
            tool_call_limit=1,
        )
        team = Team(
            model="openai:gpt-6.1-terra",
            members=[transcriber, renderer],
            instructions="""\
Ask the Transcriber to prepare timed subtitles.
Only when the subtitles are ready, ask the Renderer to embed them.
Stop if either member reports a failure.
""",
            tool_call_limit=2,
        )
        result = team.run("Add captions to the selected video.")
        result.raise_for_status()
        if not output.is_file() or not output.stat().st_size:
            raise SystemExit("No captioned video was produced. Check the tool output.")
        with (
            output.open("rb") as src,
            NamedTemporaryFile(
                prefix="captioned-", suffix=".mp4", delete=False
            ) as dest,
        ):
            copyfileobj(src, dest)
        print("Captioned video:", dest.name)


if __name__ == "__main__":
    main()
