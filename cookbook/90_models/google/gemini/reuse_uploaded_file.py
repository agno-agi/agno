"""Ask two questions about an existing Gemini file or a new temporary upload."""

import re
from argparse import ArgumentParser
from contextlib import ExitStack
from os import getenv
from pathlib import Path
from time import monotonic, sleep

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import File
from agno.models.google import Gemini
from agno.run.agent import RunCompletedEvent, RunContentEvent, RunErrorEvent
from google.genai.types import FileState

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--reuse", metavar="files/ID", help="Existing Gemini file name."
    )
    source.add_argument(
        "--path", type=Path, help="Upload an MP3, WAV, JPEG, PNG or PDF."
    )
    parser.add_argument(
        "--search",
        action="store_true",
        help="Allow external news searches about a public image.",
    )
    args = parser.parse_args()
    images = {".jpg", ".jpeg", ".png"}
    if args.reuse is not None:
        if not re.fullmatch(r"files/[a-z0-9-]+", args.reuse):
            parser.error("Use a Gemini file name such as files/your-id.")
    else:
        allowed = images if args.search else images | {".mp3", ".wav", ".pdf"}
        if args.path.suffix.lower() not in allowed or not args.path.is_file():
            parser.error(
                "Choose an existing file of a supported type. Search requires an image."
            )

    if (
        not getenv("GOOGLE_API_KEY")
        or getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() == "true"
    ):
        parser.error("Set GOOGLE_API_KEY and leave GOOGLE_GENAI_USE_VERTEXAI unset.")

    tools = []
    if args.search:
        from agno.tools.websearch import WebSearchTools

        tools.append(WebSearchTools(fixed_max_results=3))

    model = Gemini(id="gemini-3.7-flash", timeout=30)
    agent = Agent(
        model=model, tools=tools, db=InMemoryDb(), add_history_to_context=True
    )
    files = model.get_client().files
    with ExitStack() as cleanup:
        if args.reuse is not None:
            name = args.reuse
            uploaded = files.get(name=name)
        else:
            uploaded = files.upload(file=args.path)
            if not uploaded.name:
                raise RuntimeError(
                    "Check Gemini for an upload with no returned file name."
                )
            name = uploaded.name
            cleanup.callback(files.delete, name=name)
            print("Temporary upload", name, flush=True)

        deadline = monotonic() + 300
        while uploaded.state == FileState.PROCESSING:
            sleep(2)
            if monotonic() >= deadline:
                raise TimeoutError("File processing exceeded five minutes.")
            uploaded = files.get(name=name)
        if monotonic() > deadline:
            raise TimeoutError("File processing exceeded five minutes.")
        if uploaded.state != FileState.ACTIVE:
            raise RuntimeError(f"File did not become active ({uploaded.state}).")
        mime = uploaded.mime_type or ""
        if uploaded.name != name or not uploaded.uri or not mime:
            raise RuntimeError("Expected the requested file with a URI and MIME type.")

        if args.search and not mime.startswith("image/"):
            raise ValueError("Only use --search with a public image.")
        if args.search:
            prompt = (
                "Describe this public image and search for related news. Cite sources."
            )
        elif mime.startswith("audio/"):
            prompt = "Describe this recording and explain its main idea."
        elif mime.startswith("image/"):
            prompt = "Describe this image in detail."
        elif mime == "application/pdf":
            prompt = "Summarize this PDF."
        else:
            raise ValueError("Choose an audio file, an image or a PDF.")

        complete = False
        for event in agent.run(
            prompt, files=[File(external=uploaded)], stream=True, stream_events=True
        ):
            if isinstance(event, RunErrorEvent):
                raise RuntimeError(event.content)
            if isinstance(event, RunContentEvent) and event.content:
                print(event.content, end="", flush=True)
            if isinstance(event, RunCompletedEvent):
                complete = True
        if not complete:
            raise RuntimeError("The first response ended early.")
        print()

        reply = agent.run("What was the main point of your answer? Use one sentence.")
        reply.raise_for_status()
        print(reply.content)
