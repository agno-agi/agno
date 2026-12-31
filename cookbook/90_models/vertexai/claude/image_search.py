"""Identify a bridge with Claude on Vertex AI and search for recent news about it."""

from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bytes",
        action="store_true",
        help="Download the JPEG before passing it to Agno.",
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.media import Image
    from agno.models.vertexai.claude import Claude
    from agno.tools.websearch import WebSearchTools

    url = "https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
    if args.bytes:
        import httpx

        response = httpx.get(url, timeout=30)
        response.raise_for_status()
        image = Image(content=response.content, mime_type="image/jpeg", format="jpeg")
    else:
        image = Image(url=url)

    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        tools=[WebSearchTools()],
        instructions="""\
Identify the bridge using two details visible in the photo.
Search for a recent report about the bridge using only its public name.
Give the report date and link, or say if you could not verify one.
""",
    )
    agent.print_response(
        "Which bridge is this, and what has been in the news about it?",
        images=[image],
        stream=True,
    )
