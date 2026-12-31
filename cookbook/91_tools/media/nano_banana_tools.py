"""Generate a landscape or restyle one local PNG with Nano Banana."""

from argparse import ArgumentParser
from os import getenv
from pathlib import Path
from tempfile import NamedTemporaryFile

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--ratio", choices=["1:1", "2:3", "16:9"], default="16:9")
    parser.add_argument("--reference", type=Path, help="Local PNG to share with Google")
    args = parser.parse_args()
    if args.reference and (
        not args.reference.is_file() or args.reference.suffix.lower() != ".png"
    ):
        parser.error("Choose a local PNG.")
    if not getenv("OPENAI_API_KEY") or not getenv("GOOGLE_API_KEY"):
        parser.error("Set OPENAI_API_KEY and GOOGLE_API_KEY.")

    from agno.tools.nano_banana import NanoBananaTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            NanoBananaTools(
                aspect_ratio=args.ratio,
                stop_after_tool_call_tools=["create_image"],
            )
        ],
        tool_choice="required",
        tool_call_limit=1,
        send_media_to_model=False,
    )
    if args.reference:
        response = agent.run(
            "Recreate the attached scene in watercolor. Keep the composition.",
            images=[Image(filepath=args.reference, mime_type="image/png")],
        )
    else:
        response = agent.run("Paint a mountain lake at sunset in watercolor.")

    response.raise_for_status()
    if not response.images or not response.images[0].content:
        raise SystemExit("Nano Banana returned no image bytes.")
    data = response.images[0].content
    # The toolkit can return PNG or JPEG bytes.
    suffix = ".png" if data.startswith(b"\x89PNG") else ".jpg"
    with NamedTemporaryFile(prefix="lake-", suffix=suffix, delete=False) as output:
        output.write(data)
    print("Saved", output.name)
