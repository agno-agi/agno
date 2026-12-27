"""Use high image detail to read small print on a receipt."""

from argparse import ArgumentParser
from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, help="A local JPEG or PNG.")
    parser.add_argument("--detail", choices=["low", "high"], default="high")
    args = parser.parse_args()
    image = args.image or (
        Path(__file__).resolve().parents[2]
        / "11_knowledge/testing_resources/restaurant_invoice.jpeg"
    )
    if (
        not image.is_file()
        or not image.stat().st_size
        or image.suffix.lower() not in {".jpg", ".jpeg", ".png"}
    ):
        parser.error("Provide an existing, nonempty JPEG or PNG.")

    agent = Agent(model="openai:gpt-6.1-terra")
    reply = agent.run(
        "Read the small print on this receipt. List line items and prices. "
        "Mark unclear amounts as unreadable.",
        images=[Image(filepath=image, detail=args.detail)],
    )
    reply.raise_for_status()
    print("Image detail:", args.detail)
    print(reply.content)
