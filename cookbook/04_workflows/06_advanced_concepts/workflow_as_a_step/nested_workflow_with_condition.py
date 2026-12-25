"""Check the attendance figure only when a draft includes a number."""

from argparse import ArgumentParser

from agno.workflow import Condition, Step, StepInput, StepOutput, Workflow

signups = ["Jo", "Sam", "Dee", "Kai"]


def has_number(step_input: StepInput) -> bool:
    return any(char.isdigit() for char in str(step_input.input))


def check_count(step_input: StepInput) -> StepOutput:
    print("Checking the signup list.")
    return StepOutput(content=f"{len(signups)} people registered.")


def keep_draft(step_input: StepInput) -> StepOutput:
    print("Keeping the original wording.")
    return StepOutput(content=step_input.input)


def announce(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Workshop update: {step_input.previous_step_content}")


review = Workflow(
    name="Review attendance",
    steps=[
        Condition(
            name="Check numeric claims",
            evaluator=has_number,
            steps=[check_count],
            else_steps=[keep_draft],
        ),
    ],
)
newsletter = Workflow(
    name="Newsletter",
    steps=[Step(name="Review", workflow=review), announce],
)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-count", action="store_true", help="Try a draft without numbers."
    )
    args = parser.parse_args()
    draft = "Registration is open." if args.no_count else "7 people registered."
    print("Draft:", draft)
    result = newsletter.run(draft)
    result.raise_for_status()
    print(result.content)
