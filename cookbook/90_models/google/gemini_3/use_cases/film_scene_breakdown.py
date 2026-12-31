"""Compare a production clip with its script using three film specialists."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import File, Video
from agno.models.google import Gemini
from agno.team import Team

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("clip", type=Path, help="MP4 footage")
    parser.add_argument("script", type=Path, help="Matching script PDF")
    args = parser.parse_args()
    if not args.clip.is_file() or not args.script.is_file():
        parser.error("Choose an existing MP4 and PDF.")

    analyst = Agent(
        name="Video Analyst",
        role="Describe each shot, camera movement and lighting change with timestamps.",
        model=Gemini(id="gemini-3.5-flash"),
    )
    reader = Agent(
        name="Script Reader",
        role="Find scene headings, stage directions and dialogue cues with page numbers.",
        model=Gemini(id="gemini-3.5-flash"),
    )
    editor = Agent(
        name="Continuity Editor",
        role="Compare the footage and script notes for changes in props, location and timing.",
        model=Gemini(id="gemini-3.5-flash"),
    )
    team = Team(
        name="Production Team",
        model=Gemini(id="gemini-3.1-pro-preview"),
        members=[analyst, reader, editor],
        instructions="""\
Ask the video analyst and script reader for independent breakdowns.
Give both to the continuity editor. Pair timestamps with page references.
Distinguish visible discrepancies from shots outside the supplied clip.
""",
        show_members_responses=True,
    )
    team.print_response(
        "Compare this clip with its script and prepare continuity notes.",
        videos=[
            Video(content=args.clip.read_bytes(), format="mp4", mime_type="video/mp4")
        ],
        files=[
            File(
                content=args.script.read_bytes(),
                filename=args.script.name,
                mime_type="application/pdf",
            )
        ],
        stream=True,
    )
