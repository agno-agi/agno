"""Write a short story using Kimi K3 with low reasoning effort."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.moonshot import MoonShot

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    agent = Agent(model=MoonShot(id="kimi-k3", reasoning_effort="low"))
    prompt = "Write a two-sentence horror story set in a library."
    agent.print_response(prompt, stream=args.stream)
