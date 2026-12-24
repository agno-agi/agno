"""Finish a Claude conversation that ends with an assistant message."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.message import Message

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--follow-up",
        default="continue",
        help="User message to append after the assistant turn.",
    )
    args = parser.parse_args()

    from agno.models.litellm import LiteLLM

    agent = Agent(
        model=LiteLLM(
            id="anthropic/claude-sonnet-4-6",
            temperature=None,
            top_p=None,
            append_trailing_user_message=True,
            trailing_user_message_content=args.follow_up,
        ),
    )

    # Without a final user turn, Claude would treat this as an assistant prefill.
    print(f"Appended user message: {args.follow_up}")
    agent.print_response(
        [
            Message(role="user", content="What is 15 + 27?"),
            Message(role="assistant", content="I will add the two numbers."),
        ]
    )
