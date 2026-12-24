"""Identify a landmark from its URL or JPEG bytes and check a fact online."""

import asyncio
from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--jpeg", type=Path, help="Use a landmark photo you can share with DashScope."
    )
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    if args.jpeg:
        if not args.jpeg.is_file():
            parser.error("Choose an existing JPEG.")
        content = args.jpeg.read_bytes()
        if not content.startswith(b"\xff\xd8\xff"):
            parser.error("Expected a JPEG image.")
        photo = Image(content=content, format="jpeg", mime_type="image/jpeg")
    else:
        photo = Image(
            url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
        )

    from agno.models.dashscope import DashScope
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=DashScope(id="qwen3-vl-plus"),
        tools=[WebSearchTools(include_tools=["web_search"], fixed_max_results=3)],
        instructions="""\
Identify the landmark using two visible clues. If unsure, say so and stop.
Search for one fact about the landmark and link to its source.
""",
    )
    prompt = "What can you tell me about this landmark?"
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, images=[photo], stream=True))
    else:
        agent.print_response(prompt, images=[photo], stream=True)
