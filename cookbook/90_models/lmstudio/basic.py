"""Ask LM Studio for a two-sentence story."""

from argparse import ArgumentParser

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    parser.add_argument(
        "--model",
        default="qwen2.5-7b-instruct-1m",
        help="The model identifier shown in LM Studio.",
    )
    args = parser.parse_args()

    from agno.agent import Agent
    from agno.models.lmstudio import LMStudio

    agent = Agent(
        model=LMStudio(id=args.model),
    )
    prompt = "Write a two-sentence mystery set in a greenhouse."

    agent.print_response(prompt, stream=args.stream)
