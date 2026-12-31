"""Preview a notification once the agent finishes streaming a summary."""

import asyncio

from agno.agent import Agent, RunOutput
from agno.run import RunContext


def preview_notification(run_output: RunOutput, run_context: RunContext) -> None:
    """Print a local preview when the run includes a recipient."""
    recipient = (run_context.metadata or {}).get("recipient")
    if recipient and run_output.content:
        print(f"Notification preview for {recipient}: {run_output.content}")


async def main() -> None:
    agent = Agent(
        model="openai:gpt-6.1-terra",
        post_hooks=[preview_notification],
        instructions="""\
Summarize the workshop changes in one sentence.
Include the new time and location.
""",
    )
    await agent.aprint_response(
        "We are moving Friday's workshop to Room 4 and starting at 11 am instead of 10.",
        metadata={"recipient": "alex@example.com"},
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
