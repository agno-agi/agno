"""Embed a search query, summarize video segments or ask an agent about a video."""

import argparse
import json
from os import getenv
from urllib.parse import urlsplit

from agno.agent import Agent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--text", help="Search query to embed with Marengo.")
    mode.add_argument(
        "--embed-video", metavar="URL", help="Embed a public video with Marengo."
    )
    mode.add_argument(
        "--analyze",
        metavar="URL",
        help="Ask an OpenAI agent to analyze a public video with Pegasus.",
    )
    args = parser.parse_args()

    url = args.analyze if args.analyze is not None else args.embed_video
    if url is not None:
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
        ):
            parser.error("Use a public HTTPS video URL without credentials.")
    if args.text is not None and not args.text.strip():
        parser.error("Provide a nonempty search query.")
    if not getenv("TWELVELABS_API_KEY"):
        parser.error("Set TWELVELABS_API_KEY to use TwelveLabs.")
    if args.analyze and not getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY for the analysis agent.")

    from agno.tools.twelvelabs import TwelveLabsTools

    if args.analyze:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[TwelveLabsTools(enable_embed_text=False)],
            instructions="""\
Use analyze_video to inspect the supplied video.
Describe the action in two sentences. If analysis fails, explain the error.
""",
        )
        agent.print_response(f"What happens in this video? {args.analyze}", stream=True)
        return

    # The toolkit can report dimensions directly without sending vectors to a model.
    if args.embed_video:
        tools = TwelveLabsTools(
            enable_analyze_video=False, enable_embed_text=False, enable_embed_video=True
        )
        response = tools.embed_video(video_url=args.embed_video)
    else:
        tools = TwelveLabsTools(enable_analyze_video=False)
        response = tools.embed_text(text=args.text or "A flower opening in sunlight")

    try:
        result = json.loads(response)
    except json.JSONDecodeError as error:
        raise RuntimeError(response) from error
    print("Embedding model", result["model"])
    print("Dimensions", result["dimensions"])
    if args.embed_video:
        print("Segments", result["num_segments"])
        for segment in result["segments"]:
            print(
                segment["start_offset_sec"], "to", segment["end_offset_sec"], "seconds"
            )


if __name__ == "__main__":
    main()
