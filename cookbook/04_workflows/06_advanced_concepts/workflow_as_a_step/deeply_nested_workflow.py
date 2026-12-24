"""Run two nested workflows in parallel and combine their results in a third level."""

from agno.workflow import Parallel, Step, StepInput, StepOutput, Workflow


def total(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(sum(int(n) for n in str(step_input.input).split())))


def peak(step_input: StepInput) -> StepOutput:
    return StepOutput(content=str(max(int(n) for n in str(step_input.input).split())))


def summarize(step_input: StepInput) -> StepOutput:
    counts = step_input.get_step_content("Ticket counts")
    if not isinstance(counts, dict):
        raise ValueError("No ticket counts available.")
    return StepOutput(
        content=f"{counts['total']} tickets, busiest day {counts['peak']}."
    )


def report(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content=f"Weekly support report: {step_input.previous_step_content}"
    )


weekly_total = Workflow(name="Weekly total", steps=[total])
peak_day = Workflow(name="Peak day", steps=[peak])
analysis = Workflow(
    name="Ticket analysis",
    steps=[
        # Parallel takes separate branches. Its annotation currently expects lists.
        Parallel(
            Step(name="Total", workflow=weekly_total),  # type: ignore[arg-type]
            Step(name="Peak", workflow=peak_day),  # type: ignore[arg-type]
            name="Ticket counts",
        ),
        summarize,
    ],
)
weekly_report = Workflow(name="Support report", steps=[analysis, report])


if __name__ == "__main__":
    result = weekly_report.run("4 8 2 6 3")
    result.raise_for_status()
    print(result.content)
