"""Use adaptive thinking with Claude on Amazon Bedrock."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.aws import Claude

    agent = Agent(
        model=Claude(
            id="us.anthropic.claude-sonnet-4-6",
            max_tokens=4096,
            thinking={"type": "adaptive"},
            output_config={"effort": "high"},
        )
    )
    prompt = (
        "Compare recursion and iteration. When would you use each to traverse a tree?"
    )
    agent.print_response(prompt, stream=args.stream)
