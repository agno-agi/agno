"""Write a mystery inspired by a local picture."""

import argparse
from pathlib import Path

from agno.agent import Agent
from agno.media import Image

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, help="A local JPEG or PNG.")
    path = parser.parse_args().image or (
        Path(__file__).resolve().parents[2]
        / "11_knowledge/assets/restaurant_invoice.jpeg"
    )
    if (
        not path.is_file()
        or not path.stat().st_size
        or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}
    ):
        parser.error("Provide an existing, nonempty JPEG or PNG file.")

    agent = Agent(model="openai:gpt-6.1-terra")
    agent.print_response(
        "Write a three-sentence mystery inspired by one detail in this picture.",
        images=[Image(filepath=path)],
        stream=True,
    )
