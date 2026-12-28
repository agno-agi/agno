"""Collect typed settings with @pause before filtering a batch of scores."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.workflow import (
    Step,
    StepInput,
    StepOutput,
    Workflow,
    pause,
)
from agno.workflow.types import UserInputField


@pause(
    requires_user_input=True,
    user_input_schema=[
        UserInputField(name="threshold", field_type="float"),
        UserInputField(
            name="mode", field_type="str", allowed_values=["fast", "accurate"]
        ),
        UserInputField(name="batch_size", field_type="int", required=False),
    ],
)
def filter_scores(step_input: StepInput) -> StepOutput:
    settings = (step_input.additional_data or {})["user_input"]
    scores = [float(score) for score in str(step_input.input).split()]
    batch = scores[: settings["batch_size"]]
    if settings["mode"] == "fast":
        batch = [round(score, 1) for score in batch]
    selected = [value for value in batch if value >= settings["threshold"]]
    return StepOutput(
        content=f"Selected {len(selected)} of {len(batch)} scores: {selected}"
    )


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/review.db")) as db,
    ):
        workflow = Workflow(
            name="Filter scores",
            db=db,
            steps=[Step(name="Filter", executor=filter_scores)],
        )
        scores = "0.56 0.78 0.83 0.97"
        print("Scores:", scores)
        result = workflow.run(scores)
        if result.is_paused:
            for review in result.steps_requiring_user_input:
                try:
                    threshold = float(input("Threshold from 0 to 1: "))
                    if not 0 <= threshold <= 1:
                        raise ValueError("Choose a threshold from 0 to 1.")
                    mode = (
                        input(
                            "Mode (fast rounds to one decimal, accurate keeps both): "
                        )
                        .strip()
                        .lower()
                    )
                    size = input("Batch size (blank for all scores): ").strip()
                    batch_size = int(size) if size else len(scores.split())
                    if batch_size < 1:
                        raise ValueError("Choose a positive batch size.")
                    review.set_user_input(
                        threshold=threshold, mode=mode, batch_size=batch_size
                    )
                except ValueError as exc:
                    raise SystemExit(f"Invalid settings: {exc}") from exc
            result = workflow.continue_run(result)
        result.raise_for_status()
        print(result.content)
