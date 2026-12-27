"""Preview one notification after a team finishes streaming its report."""

import asyncio

from agno.run import RunContext
from agno.run.team import TeamRunOutput
from agno.team import Team


def preview_notification(run_output: TeamRunOutput, run_context: RunContext) -> None:
    """Show the complete report locally for the recipient in the run metadata."""
    recipient = (run_context.metadata or {}).get("email")
    if recipient:
        print(f"Notification preview for {recipient}: {run_output.content}")


async def main() -> None:
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[],
        post_hooks=[preview_notification],
        instructions="""\
Summarize the sample revenue change in one sentence.
Include the amount and percentage increase.
""",
    )
    await team.aprint_response(
        "Fictional store revenue rose from $100 to $120. Write a short report.",
        metadata={"email": "reviewer@example.com"},
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
