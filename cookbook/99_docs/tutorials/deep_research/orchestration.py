"""Compare selective delegation and independent reviews of the same evidence."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.google import Gemini
from agno.run.agent import RunOutput
from agno.team import Team, TeamMode
from review import QUESTION, build_review

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--broadcast", action="store_true", help="Ask both reviewers independently."
    )
    args = parser.parse_args()

    memo = build_review().run(QUESTION)
    memo.raise_for_status()
    if not memo.content:
        raise RuntimeError(f"Review failed: {memo.content}")

    model = Gemini(id="gemini-3.1-pro-preview")
    finance = Agent(
        name="Finance",
        model=model,
        role="Assess margin quality and missing cost evidence.",
    )
    operations = Agent(
        name="Operations", model=model, role="Examine delays and seasonal demand."
    )
    team = Team(
        model=model,
        members=[finance, operations],
        mode=TeamMode.broadcast if args.broadcast else TeamMode.coordinate,
        instructions="""\
Consult the relevant reviewers and weigh the evidence on the Alder pilot.
Report disagreements and propose one follow-up question. Do not take action.
""",
    )
    result = team.run(str(memo.content))
    result.raise_for_status()
    consulted = result.member_responses or []
    if (
        args.broadcast
        and len(
            {review.agent_name for review in consulted if isinstance(review, RunOutput)}
        )
        < 2
    ):
        raise RuntimeError(
            "Broadcast review is incomplete. Both reviewers must respond."
        )
    for review in consulted:
        review.raise_for_status()
        print(
            review.agent_name if isinstance(review, RunOutput) else review.team_name,
            review.content,
        )
    print("Lead review", result.content)
