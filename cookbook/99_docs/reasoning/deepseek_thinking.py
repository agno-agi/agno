"""Compare a direct DeepSeek answer with a response written by Claude."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--claude",
        action="store_true",
        help="Send the first pass to Claude for the final answer.",
    )
    args = parser.parse_args()

    reasoner = DeepSeek(id="deepseek-v4-flash", use_thinking=True)
    if args.claude:
        from agno.models.anthropic import Claude

        agent = Agent(model=Claude(id="claude-sonnet-4-6"), reasoning_model=reasoner)
    else:
        agent = Agent(model=reasoner)

    agent.print_response(
        "Which is larger, 9.11 or 9.9? Explain using place value.", stream=True
    )
