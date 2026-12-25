"""Choose a MiMo thinking setting for a science question."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.xiaomi import MiMo

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--thinking",
        choices=("default", "on", "off"),
        default="on",
        help="Use the model default, enable thinking, or disable it.",
    )
    args = parser.parse_args()
    thinking = None if args.thinking == "default" else args.thinking == "on"

    agent = Agent(model=MiMo(id="mimo-v2.5-pro", use_thinking=thinking))
    prompt = "Why is the sky blue?"
    agent.print_response(prompt, stream=True)
