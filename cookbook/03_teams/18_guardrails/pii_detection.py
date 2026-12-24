"""Block an example email before delegation. Try --mask to replace it with asterisks."""

import argparse

from agno.agent import Agent
from agno.guardrails import PIIDetectionGuardrail
from agno.run import RunStatus
from agno.team import Team


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mask", action="store_true", help="Mask matching input and continue."
    )
    args = parser.parse_args()

    writer = Agent(
        id="writer",
        name="Support Writer",
        role="Draft a short reply about correcting a receipt.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        members=[writer],
        model="openai:gpt-6.1-terra",
        pre_hooks=[PIIDetectionGuardrail(mask_pii=args.mask)],
        instructions="""\
Ask the Support Writer for a draft and return the reply.
Leave out contact details and do not send any email.""",
    )

    result = team.run("How do I correct the receipt sent to pat@example.com?")
    print("Run status:", result.status.value)
    if result.status == RunStatus.completed:
        print(result.content)
    else:
        print("No reply. Check the guardrail or run error above.")
