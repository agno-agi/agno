"""Save a workflow and restore a custom executor by name with a registry."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.workflow import Step, StepInput, StepOutput, Workflow, get_workflow_by_id

db = SqliteDb(db_file="tmp/save_custom_steps.db", id="save_custom_steps-db")

content_agent = Agent(
    model="openai:gpt-6.1-terra",
    name="Content Creator",
    instructions="Create well-structured content from input data",
)


# Custom executor function (will be serialized by name and restored via registry)
def transform_content(step_input: StepInput) -> StepOutput:
    """Custom executor function that transforms content."""
    previous_content = step_input.previous_step_content or ""
    transformed = f"[TRANSFORMED] {previous_content} [END]"
    print("Transform: Applied transformation to content")
    return StepOutput(
        step_name="TransformContent",
        content=transformed,
        success=True,
    )


registry = Registry(
    name="Custom Steps Registry",
    functions=[transform_content],
)

content_step = Step(
    name="CreateContent",
    description="Create initial content using the agent",
    agent=content_agent,
)

transform_step = Step(
    name="TransformContent",
    description="Transform the content using custom function",
    executor=transform_content,
)

workflow = Workflow(
    name="Custom Executor Workflow",
    description="Create content with agent, then transform with custom function",
    steps=[
        content_step,
        transform_step,
    ],
    db=db,
)

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Send the example input to OpenAI."
    )
    args = parser.parse_args()
    version = workflow.save(db=db)
    if version is None:
        raise RuntimeError("Could not save the workflow.")
    loaded_workflow = get_workflow_by_id(
        db=db, id=workflow.id, version=version, registry=registry, strict=True
    )
    if loaded_workflow is None:
        raise RuntimeError("Could not reload the workflow.")
    print(f"Loaded {loaded_workflow.name} version {version}")
    for step in loaded_workflow.steps:
        print(f"  {step.name} ({type(step).__name__})")
    preview = loaded_workflow.steps[1].executor(
        StepInput(previous_step_content="Release notes")
    )
    print(preview.content)
    if args.run:
        loaded_workflow.print_response(
            input="Draft a two-sentence update about offline exports.", stream=True
        )
