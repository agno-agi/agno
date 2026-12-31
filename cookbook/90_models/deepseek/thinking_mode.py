"""Choose whether DeepSeek reasons before answering."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--thinking",
        choices=("default", "on", "off"),
        default="default",
        help="Use the model default, enable thinking, or disable it.",
    )
    args = parser.parse_args()
    thinking = None if args.thinking == "default" else args.thinking == "on"

    agent = Agent(model=DeepSeek(id="deepseek-v4-flash", use_thinking=thinking))
    prompt = "Why is the sky blue?"
    agent.print_response(prompt, stream=True)
