"""Embed timed SRT captions in a local MP4 without calling a model."""

import argparse
import math
from functools import partialmethod
from os import getenv
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile, TemporaryDirectory

SAMPLE = """1
00:00:00,000 --> 00:00:03,000
About Agno

2
00:00:04,000 --> 00:00:07,000
A short introduction
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", nargs="?", type=Path, help="Path to a short MP4.")
    parser.add_argument(
        "--srt", type=Path, help="A UTF-8 subtitle file with cue times."
    )
    args = parser.parse_args()
    video = args.video or (
        Path(__file__).resolve().parents[1]
        / "11_knowledge/testing_resources/agno_description.mp4"
    )
    video = video.resolve()
    if not video.is_file() or video.suffix.lower() != ".mp4":
        parser.error("Provide an existing MP4 file.")

    from agno.tools.moviepy_video import MoviePyVideoTools

    # Use Pillow's default font unless a local font file is supplied.
    class CaptionTools(MoviePyVideoTools):
        create_caption_clips = partialmethod(
            MoviePyVideoTools.create_caption_clips, font=getenv("CAPTION_FONT_PATH")
        )

    tools = CaptionTools()
    subtitles = args.srt.read_text(encoding="utf-8-sig") if args.srt else SAMPLE
    with TemporaryDirectory() as folder:
        srt = Path(folder) / "captions.srt"
        output = Path(folder) / "video.mp4"
        words = tools.parse_srt(subtitles)
        if not words or any(
            not math.isfinite(word["end"]) or not 0 <= word["start"] < word["end"]
            for word in words
        ):
            raise ValueError("Expected timestamped SRT subtitles.")
        saved = tools.create_srt(subtitles, str(srt))
        if saved != str(srt):
            raise RuntimeError(saved)
        saved = tools.embed_captions(str(video), str(srt), str(output))
        if saved != str(output):
            raise RuntimeError(saved)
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
