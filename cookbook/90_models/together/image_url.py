"""Identify a bridge by URL and optionally ask a follow-up using chat history."""

from argparse import ArgumentParser
from os import environ

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Image

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--follow-up",
        action="store_true",
        help="Ask a second question using the first turn.",
    )
    args = parser.parse_args()
    if not environ.get("TOGETHER_VISION_MODEL_ID"):
        parser.error("Set TOGETHER_VISION_MODEL_ID to a model that accepts images.")

    from agno.models.together import Together

    agent = Agent(
        model=Together(id=environ["TOGETHER_VISION_MODEL_ID"]),
        db=InMemoryDb(),
        add_history_to_context=True,
        num_history_runs=1,
    )
    agent.print_response(
        "Which bridge is this? Describe two details you can see.",
        images=[
            Image(
                url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
            )
        ],
        stream=True,
    )
    if args.follow_up:
        agent.print_response("Where could I find more photographs of that bridge?")
