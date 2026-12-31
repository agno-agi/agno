"""Use recent workflow inputs to pick a new angle for a repeat topic."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, StepInput, StepOutput, Workflow


def choose_angle(step_input: StepInput) -> StepOutput:
    history = step_input.get_workflow_history(num_runs=5)
    topic = step_input.input.strip().casefold()
    for previous_topic, draft in reversed(history):
        if previous_topic.strip().casefold() == topic:
            return StepOutput(
                content=f"Write a follow-up with a new example.\nPrevious draft: {draft}\n"
                f"Notes: {step_input.previous_step_content}"
            )
    return StepOutput(
        content=f"Write an introduction.\nNotes: {step_input.previous_step_content}"
    )


if __name__ == "__main__":
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Name the topic and outline two concepts a beginner should understand.
Include a practical example for each.
""",
    )
    writer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Write one short newsletter paragraph from the notes.
Follow the editor's direction and avoid repeating examples from any previous draft.
""",
    )
    workflow = Workflow(
        name="Newsletter editor",
        db=InMemoryDb(),
        steps=[
            Step(name="Gather notes", agent=researcher),
            Step(name="Choose angle", executor=choose_angle),
            Step(name="Write draft", agent=writer),
        ],
    )

    print("Enter 'Python generators' twice to compare drafts. Type exit to finish.")
    workflow.cli_app(session_id="newsletter", user="Topic", emoji="", stream=True)
