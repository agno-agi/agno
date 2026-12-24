"""Format a workshop plan as a dated handout. Try --outline for a checklist."""

import argparse
from datetime import date

from agno.agent import Agent
from agno.exceptions import OutputCheckError
from agno.run import RunStatus
from agno.run.agent import RunOutput
from pydantic import BaseModel


class Outline(BaseModel):
    supplies: list[str]
    steps: list[str]


def format_handout(run_output: RunOutput) -> None:
    if not isinstance(run_output.content, str) or not run_output.content.strip():
        raise OutputCheckError("No plan to format.")
    run_output.content = (
        f"# Workshop plan\n\n{run_output.content.strip()}\n\n"
        f"Draft for facilitator review · {date.today().isoformat()}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--outline",
        action="store_true",
        help="Use a second model call to organize the handout.",
    )
    args = parser.parse_args()

    editor = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=Outline,
        instructions="""\
Extract the required supplies and timed steps from the plan.
Keep the activities in order. Use one short sentence per step.""",
    )

    def make_checklist(run_output: RunOutput) -> None:
        # Formatting is optional. Keep the original plan if the editor fails.
        try:
            result = editor.run(run_output.content or "")
            result.raise_for_status()
            outline = result.content
            if (
                not isinstance(outline, Outline)
                or not outline.supplies
                or not outline.steps
            ):
                raise ValueError("Incomplete outline.")
        except Exception:
            print("Checklist unavailable. Using the original plan.")
            return

        supplies = ", ".join(outline.supplies)
        steps = "\n".join(f"- [ ] {step}" for step in outline.steps)
        run_output.content = f"Supplies: {supplies}\n\n{steps}"

    planner = Agent(
        model="openai:gpt-6.1-terra",
        post_hooks=[make_checklist, format_handout]
        if args.outline
        else [format_handout],
        instructions="""\
Plan a hands-on workshop using the materials available.
Give each activity a duration and keep the plan within the time limit.""",
    )

    answer = planner.run(
        "Plan a 20-minute icebreaker for six teammates using pens and paper."
    )
    if answer.status != RunStatus.completed:
        raise SystemExit("Could not prepare a handout.")
    print(answer.content)
