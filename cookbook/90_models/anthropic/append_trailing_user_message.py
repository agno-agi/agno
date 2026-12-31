"""Continue an assistant message with a trailing user turn."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.anthropic import Claude

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--custom",
        action="store_true",
        help="Replace the default continuation with an explicit request.",
    )
    args = parser.parse_args()
    model = Claude(id="claude-sonnet-4-6", append_trailing_user_message=True)
    if args.custom:
        model.trailing_user_message_content = "Explain the addition in one sentence."

    # The reasoning stage supplies the assistant message for the final model.
    agent = Agent(
        model=model,
        reasoning_model=Claude(id="claude-opus-4-7", thinking={"type": "adaptive"}),
    )
    result = agent.run("What is 15 + 27?")
    result.raise_for_status()
    print("Trailing user turn:", model.trailing_user_message_content)
    print(result.content)
