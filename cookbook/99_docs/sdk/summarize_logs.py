"""Filter sample log entries in Python, then summarize the errors with an agent."""

from agno.agent import Agent
from agno.workflow import Step, StepInput, StepOutput, Workflow


def filter_errors(step_input: StepInput) -> StepOutput:
    lines = str(step_input.input).splitlines()
    errors = [line for line in lines if line.startswith("ERROR ")]
    return StepOutput(content="\n".join(errors) or "No errors found.")


summarizer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="Group errors by service and report the count for each service.",
)

summarize_logs = Workflow(
    id="summarize-logs",
    name="Summarize Logs",
    steps=[
        Step(name="Filter errors", executor=filter_errors),
        Step(name="Summarize errors", agent=summarizer),
    ],
)

if __name__ == "__main__":
    result = summarize_logs.run("INFO api started\nERROR api timeout\nERROR db timeout")
    result.raise_for_status(expected_steps=["Filter errors", "Summarize errors"])
    for step in result.step_results:
        if not isinstance(step, list):
            print(step.step_name, step.content)
