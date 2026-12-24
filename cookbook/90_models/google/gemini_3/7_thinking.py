"""Try a resource allocation puzzle with a choice of Gemini thinking levels."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--level", choices=["low", "high"], default="high")
    args = parser.parse_args()
    agent = Agent(
        model=Gemini(
            id="gemini-3.1-pro-preview",
            thinking_level=args.level,
            include_thoughts=True,
        )
    )
    agent.print_response(
        "A ferry can carry 100 kg per trip. Packages weigh 60, 50, 40, 30 and 20 kg. "
        "Find the fewest trips and show a loading plan that proves your answer.",
        stream=True,
    )
