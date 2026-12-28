"""Confirm a routing decision before the selected handler runs."""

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


def billing(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Billing needs the invoice number.")


def support(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Support needs the error message.")


billing_step = Step(name="Billing", executor=billing)
support_step = Step(name="Support", executor=support)


def choose_handler(step_input: StepInput):
    return [billing_step] if "invoice" in str(step_input.input) else [support_step]


router = Router(
    name="Assign ticket",
    choices=[billing_step, support_step],
    selector=choose_handler,
    human_review=HumanReview(
        requires_confirmation=True,
        confirmation_message="Route this ticket to a handler?",
        on_reject=OnReject.cancel,
    ),
)


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(name="Help desk", steps=[router], db=db)
        ticket = "I need a copy of my invoice."
        print(ticket)
        result = workflow.run(ticket)
        if result.is_paused:
            for review in result.steps_requiring_confirmation:
                print(review.confirmation_message)
                if input("Proceed? [y/N] ").strip().lower() in {"y", "yes"}:
                    review.confirm()
                else:
                    review.reject()
            result = workflow.continue_run(result)
        if result.is_cancelled:
            print("Routing cancelled.")
        else:
            result.raise_for_status()
            print(result.content)
