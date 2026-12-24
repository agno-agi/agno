"""Turn a game idea into a structured pitch and send it to a review team."""

from argparse import ArgumentParser
from mimetypes import guess_extension
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.models.google import Gemini
from agno.team import Team
from pydantic import BaseModel, Field


class GamePitch(BaseModel):
    title: str
    tagline: str
    genre: str
    platform: list[str]
    target_audience: str
    core_mechanic: str
    setting: str
    unique_selling_points: list[str]
    comparable_titles: list[str]
    monetization: str
    elevator_pitch: str = Field(description="One paragraph")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--illustrate", action="store_true", help="Make a separate image request"
    )
    args = parser.parse_args()
    idea = (
        "A marine biologist photographs bioluminescent creatures in deep-sea caves. "
        "Each dive adds discoveries to a shared field guide."
    )

    writer = Agent(
        name="Pitch Writer",
        model=Gemini(id="gemini-3.1-pro-preview"),
        output_schema=GamePitch,
    )
    run = writer.run(f"Pitch an original game built on this idea. {idea}")
    run.raise_for_status()
    pitch = run.content
    if not isinstance(pitch, GamePitch):
        raise RuntimeError("Expected a structured game pitch.")
    print(pitch.title, pitch.tagline, pitch.elevator_pitch, sep="\n")

    if args.illustrate:
        artist = Agent(
            model=Gemini(
                id="gemini-3.1-flash-image", response_modalities=["TEXT", "IMAGE"]
            )
        )
        art = artist.run(
            f"Paint an original underwater cave landscape for this setting. {pitch.setting}"
        )
        art.raise_for_status()
        if not art.images or not art.images[0].content:
            raise RuntimeError("Gemini returned no concept art.")
        suffix = guess_extension(art.images[0].mime_type or "image/png") or ".bin"
        with NamedTemporaryFile(suffix=suffix, delete=False) as output:
            output.write(art.images[0].content)
        print("Saved concept art to", output.name)

    analyst = Agent(
        name="Market Analyst",
        role="Use Google Search to check comparable games and cite evidence.",
        model=Gemini(id="gemini-3.5-flash", search=True),
    )
    director = Agent(
        name="Creative Director",
        role="Review the core mechanic and suggest a playable prototype.",
        model=Gemini(id="gemini-3.5-flash"),
    )
    board = Team(
        name="Review Board",
        model=Gemini(id="gemini-3.1-pro-preview"),
        members=[analyst, director],
        instructions="""\
Ask both reviewers for feedback. Summarize the strongest objection.
Recommend whether to prototype, revise or pass.
""",
        show_members_responses=True,
    )
    board.print_response(f"Review this pitch.\n{pitch.model_dump_json()}", stream=True)
