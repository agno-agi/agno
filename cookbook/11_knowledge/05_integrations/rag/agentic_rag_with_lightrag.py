"""Upload the coffee guide to a local LightRAG server and ask about its contents."""

import argparse
import asyncio
from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.lightrag import LightRag


async def main(upload: bool) -> None:
    guide = Path(__file__).resolve().parents[2] / "testing_resources/coffee.md"
    knowledge = Knowledge(
        vector_db=LightRag(
            server_url="http://localhost:9621", api_key=getenv("LIGHTRAG_API_KEY")
        ),
    )
    if upload:
        # The server owns the graph and keeps uploads between runs.
        await knowledge.ainsert(name="Coffee guide", path=str(guide))
        print(
            "Check the LightRAG dashboard for coffee.md. Once indexed, run again without --upload."
        )
        return

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        instructions="""\
Search the coffee guide for drinks made with espresso.
Compare their ingredients and milk ratios using the guide.
""",
    )
    await agent.aprint_response(
        "Which drinks use espresso, and how do their milk ratios differ?", stream=True
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--upload",
        action="store_true",
        help="Upload the bundled guide before querying.",
    )
    asyncio.run(main(upload=parser.parse_args().upload))
