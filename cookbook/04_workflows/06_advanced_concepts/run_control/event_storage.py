"""Compare the events streamed live with the ones saved for later inspection."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run.agent import RunEvent
from agno.run.workflow import WorkflowRunEvent
from agno.workflow import Parallel, Step, StepInput, StepOutput, Workflow


def count_words(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Word count: {len(step_input.input.split())}")


def check_link(step_input: StepInput) -> StepOutput:
    has_link = "https://" in step_input.input
    return StepOutput(content=f"Includes a link: {has_link}")


if __name__ == "__main__":
    editor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Review the two checks on a newsletter announcement.
Recommend a change if the announcement lacks a link or exceeds 30 words.
""",
    )
    workflow = Workflow(
        name="Announcement review",
        db=InMemoryDb(),
        steps=[
            Parallel(
                Step(name="Length", executor=count_words),
                Step(name="Link", executor=check_link),
                name="Checks",
            ),
            Step(name="Review", agent=editor),
        ],
        store_events=True,
        events_to_skip=[
            WorkflowRunEvent.parallel_execution_started,
            WorkflowRunEvent.step_started,
            RunEvent.run_content,
        ],
    )

    announcement = "Join our weekend workshop on growing herbs indoors."
    for event in workflow.run(input=announcement, stream=True, stream_events=True):
        print("Live:", event.event)

    saved = workflow.get_last_run_output()
    print("Review:", saved.content)
    for event in saved.events:
        print("Stored:", event.event)
