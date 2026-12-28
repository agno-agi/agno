"""Pass a small CSV file to a workflow and summarize a book donation drive."""

from csv import DictReader
from io import StringIO

from agno.media import File
from agno.workflow import Step, StepInput, StepOutput, Workflow


def read_donations(step_input: StepInput) -> StepOutput:
    if not step_input.files:
        raise ValueError("Attach the donation CSV.")
    attachment = step_input.files[0]
    data = attachment.get_content_bytes()
    if not data:
        raise ValueError("The donation CSV is empty.")
    rows = list(DictReader(StringIO(data.decode("utf-8"))))
    print("Read", len(rows), "rows from", attachment.filename)
    return StepOutput(content=rows)


def summarize(step_input: StepInput) -> StepOutput:
    rows = step_input.previous_step_content
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected at least one donation.")
    total = sum(int(row["books"]) for row in rows)
    branches = {row["branch"] for row in rows}
    return StepOutput(content=f"{total} books donated across {len(branches)} branches.")


if __name__ == "__main__":
    donations = File(
        filename="donations.csv",
        mime_type="text/csv",
        content=b"branch,books\nNorth,12\nSouth,7\nWest,5\n",
    )
    workflow = Workflow(
        name="Book donations",
        steps=[
            Step(name="Read", executor=read_donations, max_retries=0),
            Step(name="Summarize", executor=summarize, max_retries=0),
        ],
    )
    result = workflow.run("Count donated books.", files=[donations])
    result.raise_for_status()
    print(result.content)
