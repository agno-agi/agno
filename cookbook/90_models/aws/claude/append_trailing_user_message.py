"""Continue an assistant message on Amazon Bedrock with a trailing user turn."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.message import Message

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--custom",
        action="store_true",
        help="Replace the default continuation with an explicit request.",
    )
    args = parser.parse_args()

    from agno.models.aws import Claude

    model = Claude(
        id="us.anthropic.claude-sonnet-4-6", append_trailing_user_message=True
    )
    if args.custom:
        model.trailing_user_message_content = "Explain the addition in one sentence."

    agent = Agent(model=model)
    history = [
        Message(role="user", content="What is 15 + 27?"),
        Message(role="assistant", content="15 + 27 = 42."),
    ]
    result = agent.run(history)
    result.raise_for_status()
    print("Trailing user turn:", model.trailing_user_message_content)
    print(result.content)
