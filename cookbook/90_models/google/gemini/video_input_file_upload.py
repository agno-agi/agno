"""Ask about a Gemini video. Clean up new uploads and leave reused files intact."""

import re
from argparse import ArgumentParser
from contextlib import ExitStack
from pathlib import Path
from time import sleep

from agno.agent import Agent
from agno.media import File
from agno.models.google import Gemini
from google.genai.types import FileState

if __name__ == "__main__":
    sample = (
        Path(__file__).resolve().parents[3]
        / "11_knowledge/testing_resources/agno_description.mp4"
    )
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--path",
        type=Path,
        default=sample,
        help="An MP4 to upload instead of the sample.",
    )
    source.add_argument(
        "--reuse", metavar="files/ID", help="An existing Gemini file name."
    )
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()
    if args.reuse is not None:
        if not re.fullmatch(r"files/[a-z0-9-]+", args.reuse):
            parser.error("Use the Gemini file name in the form files/your-id.")
    elif args.path.suffix.lower() != ".mp4" or not args.path.is_file():
        parser.error("Provide a path to an existing MP4.")

    model = Gemini(id="gemini-3.7-flash")
    agent = Agent(model=model)
    files = model.get_client().files
    with ExitStack() as cleanup:
        if args.reuse is not None:
            name = args.reuse
            uploaded = files.get(name=name)
        else:
            uploaded = files.upload(file=args.path)
            if not uploaded.name:
                raise RuntimeError("Gemini returned no file name.")
            name = uploaded.name
            cleanup.callback(files.delete, name=name)

        for _ in range(30):
            if uploaded.state != FileState.PROCESSING:
                break
            sleep(1)
            uploaded = files.get(name=name)
        if uploaded.state != FileState.ACTIVE:
            raise RuntimeError(f"Video did not become active ({uploaded.state}).")
        if (
            uploaded.name != name
            or not uploaded.uri
            or not (uploaded.mime_type or "").startswith("video/")
        ):
            raise RuntimeError("Expected the requested video with a Gemini file URI.")

        prompt = "Summarize this video and give the timestamp of one key moment."
        video = File(external=uploaded)
        if args.stream:
            agent.print_response(prompt, files=[video], stream=True)
        else:
            reply = agent.run(prompt, files=[video])
            reply.raise_for_status()
            print(reply.content)
