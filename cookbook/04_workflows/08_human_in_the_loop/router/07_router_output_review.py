"""Review a draft and choose a different route if the first draft needs work."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import (
    HumanReview,
    OnReject,
    Router,
    Step,
    StepInput,
    StepOutput,
    Workflow,
)


def short(step_input: StepInput) -> StepOutput:
    return StepOutput(content="The library closes early today.")


def detailed(step_input: StepInput) -> StepOutput:
    return StepOutput(content="The library closes at 4 pm today for maintenance.")


short_draft = Step(name="short", executor=short)


def select_short(step_input: StepInput):
    return [short_draft]


router = Router(
    name="Draft notice",
    selector=select_short,
    choices=[short_draft, Step(name="detailed", executor=detailed)],
    human_review=HumanReview(
        requires_output_review=True,
        on_reject=OnReject.retry,
    ),
)


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(name="Library notice", steps=[router], db=db)
        result = workflow.run("Announce today's early closing.")
        reroutes_left = 2
        while result.is_paused:
            for review in result.steps_requiring_output_review:
                if not review.step_output:
                    raise RuntimeError("No draft available for review.")
                for draft in review.step_output.steps or [review.step_output]:
                    print(draft.content)
                answer = (
                    input("Approve, choose again or cancel? [a/r/C] ").strip().lower()
                )
                if answer == "a":
                    review.confirm()
                elif answer == "r" and reroutes_left:
                    reroutes_left -= 1
                    review.reject()
                else:
                    if answer == "r":
                        print("Reached the limit of two reroutes.")
                    review.on_reject = OnReject.cancel
                    review.reject()
            for review in result.steps_requiring_route:
                choices = review.available_choices or []
                print("Available drafts:", ", ".join(choices))
                selection = input("Choose a draft: ").strip().lower()
                if selection not in choices:
                    raise SystemExit("Choose short or detailed.")
                review.select(selection)
            result = workflow.continue_run(result)
        if result.is_cancelled:
            print("Review cancelled.")
        else:
            result.raise_for_status()
            print(result.content)
