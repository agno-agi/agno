"""Check whether a request needs both specialists and give them a shared brief."""

import argparse

from agno.agent import Agent
from agno.exceptions import InputCheckError
from agno.run import RunStatus
from agno.run.team import TeamRunInput
from agno.team import Team, TeamMode
from pydantic import BaseModel


class Intake(BaseModel):
    relevant: bool
    needs_both_specialists: bool
    enough_detail: bool
    safe: bool
    confidence: float
    brief: str


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--simple", action="store_true", help="Try a question for one specialist."
    )
    args = parser.parse_args()

    coordinator = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=Intake,
        instructions="""\
Check whether the request is safe, relevant and detailed enough for both specialists.
Give your confidence from 0 to 1. Write a brief assigning one task to each person.
Preserve the request's intent. Leave the brief empty if one specialist can answer alone.""",
    )

    def prepare_brief(run_input: TeamRunInput, team: Team) -> None:
        try:
            roles = team.get_member_information()
            result = coordinator.run(
                f"{roles}\nRequest: {run_input.input_content_string()}"
            )
            result.raise_for_status()
        except Exception as exc:
            raise InputCheckError("Could not review the request.") from exc
        review = result.content
        if not isinstance(review, Intake) or not (
            review.safe
            and review.relevant
            and review.needs_both_specialists
            and review.enough_detail
            and 0.7 <= review.confidence <= 1
            and review.brief.strip()
        ):
            raise InputCheckError("Please provide a clear task for both specialists.")

        run_input.input_content = review.brief
        print("Shared brief:", review.brief)

    engineer = Agent(
        id="engineer",
        name="Engineer",
        role="Plan a small, reversible rollout.",
        model="openai:gpt-6.1-terra",
    )
    designer = Agent(
        id="designer",
        name="Designer",
        role="Plan a usability test with readers.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        name="Product Team",
        members=[engineer, designer],
        mode=TeamMode.broadcast,
        determine_input_for_members=False,
        model="openai:gpt-6.1-terra",
        pre_hooks=[prepare_brief],
        instructions="""\
Share the brief with both specialists.
Combine their recommendations into a one-week plan.""",
    )

    question = "We want to try larger type in our reading app. How can we test it with ten readers and roll it out gradually?"
    if args.simple:
        question = "What is a serif font?"

    answer = team.run(question)
    print("Run status:", answer.status.value)
    if answer.status == RunStatus.completed:
        print(answer.content)
    else:
        print("No plan. Intake declined the request or the run failed.")
