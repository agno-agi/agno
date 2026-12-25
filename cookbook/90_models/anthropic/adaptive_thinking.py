"""Use adaptive thinking with Claude on the Anthropic API."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.anthropic import Claude

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()
    agent = Agent(
        model=Claude(
            id="claude-sonnet-4-6",
            max_tokens=4096,
            thinking={"type": "adaptive"},
            output_config={"effort": "high"},
        )
    )
    prompt = (
        "Compare recursion and iteration. When would you use each to traverse a tree?"
    )
    agent.print_response(prompt, stream=args.stream)
