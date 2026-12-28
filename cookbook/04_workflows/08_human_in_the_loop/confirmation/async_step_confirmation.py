"""Pause an async step and resume the same workflow with acontinue_run."""

import asyncio
from tempfile import TemporaryDirectory

from agno.db.sqlite import AsyncSqliteDb
from agno.workflow import Step, StepInput, StepOutput, Workflow, pause


@pause(
    requires_confirmation=True, confirmation_message="Count the words in this draft?"
)
async def count_words(step_input: StepInput) -> StepOutput:
    text = str(step_input.input)
    words = await asyncio.to_thread(text.split)
    return StepOutput(content=f"Word count: {len(words)}")


def report(step_input: StepInput) -> StepOutput:
    count = step_input.get_step_output("Count")
    return StepOutput(
        content=count.content if count and count.content else "Count skipped."
    )


async def main():
    with TemporaryDirectory() as folder:
        db = AsyncSqliteDb(db_file=f"{folder}/review.db")
        try:
            workflow = Workflow(
                name="Draft check",
                db=db,
                steps=[
                    Step(name="Count", executor=count_words),
                    Step(name="Report", executor=report),
                ],
            )
            draft = "Bring a book to share."
            print(draft)
            result = await workflow.arun(draft)
            if result.is_paused:
                for review in result.steps_requiring_confirmation:
                    print(review.confirmation_message)
                    choice = await asyncio.to_thread(input, "Proceed? [y/N] ")
                    if choice.strip().lower() in {"y", "yes"}:
                        review.confirm()
                    else:
                        review.reject()
                result = await workflow.acontinue_run(result)
            result.raise_for_status()
            print(result.content)
        finally:
            await db.close()


if __name__ == "__main__":
    asyncio.run(main())
