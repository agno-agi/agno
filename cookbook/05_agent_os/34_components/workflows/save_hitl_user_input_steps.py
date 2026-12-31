"""Restore input fields and use --run to enter preferences before generating content."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.workflow import (
    HumanReview,
    Step,
    StepInput,
    StepOutput,
    Workflow,
    get_workflow_by_id,
)
from agno.workflow.types import UserInputField

db = SqliteDb(
    db_file="tmp/save_hitl_user_input_steps.db", id="save_hitl_user_input_steps-db"
)

content_agent = Agent(
    id="hitl-input-content-gen",
    name="Content Generator",
    model="openai:gpt-6.1-terra",
    instructions="""\
Generate content based on the topic and user preferences provided.
Respect the tone, length, and format specified by the user.
""",
)


def format_output(step_input: StepInput) -> StepOutput:
    """Format the final output."""
    content = step_input.previous_step_content or "No content generated"
    return StepOutput(content=f"=== GENERATED CONTENT ===\n\n{content}\n\n=== END ===")


registry = Registry(
    name="HITL User Input Registry",
    agents=[content_agent],
    functions=[format_output],
    dbs=[db],
)

workflow = Workflow(
    name="HITL User Input Workflow",
    description="Workflow that collects user preferences before generating content",
    steps=[
        Step(
            name="GenerateContent",
            description="Generate content with user-specified preferences",
            agent=content_agent,
            human_review=HumanReview(
                requires_user_input=True,
                user_input_message="Please provide your content preferences:",
                user_input_schema=[
                    UserInputField(
                        name="tone",
                        field_type="str",
                        description="Tone: 'formal', 'casual', or 'technical'",
                        required=True,
                    ).to_dict(),
                    UserInputField(
                        name="length",
                        field_type="str",
                        description="Length: 'short', 'medium', or 'long'",
                        required=True,
                    ).to_dict(),
                    UserInputField(
                        name="include_examples",
                        field_type="bool",
                        description="Include practical examples?",
                        required=False,
                    ).to_dict(),
                ],
            ),
        ),
        Step(
            name="FormatOutput",
            description="Format the generated content",
            executor=format_output,
        ),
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
        if step.human_review and step.human_review.requires_user_input:
            review = step.human_review
            print(
                review.user_input_message,
                [field["name"] for field in review.user_input_schema],
            )
    if args.run:
        run_output = loaded_workflow.run("Python async programming")

        # Handle HITL pauses
        while run_output.is_paused:
            for requirement in run_output.steps_requiring_user_input:
                print(f"\n[HITL] Step '{requirement.step_name}' requires user input")
                print(f"[HITL] {requirement.user_input_message}")

                if requirement.user_input_schema:
                    print("\nFields (* = required):")
                    user_values = {}
                    for field in requirement.user_input_schema:
                        marker = "*" if field.required else ""
                        desc = f" - {field.description}" if field.description else ""
                        prompt = f"  {field.name}{marker} ({field.field_type}){desc}: "

                        value = input(prompt).strip()
                        while field.required and not value:
                            value = input(prompt).strip()
                        if value:
                            if field.field_type == "bool":
                                user_values[field.name] = value.lower() in (
                                    "true",
                                    "yes",
                                    "1",
                                    "y",
                                )
                            else:
                                user_values[field.name] = value
                    requirement.set_user_input(**user_values)
                    print("\n[HITL] Preferences received")

            run_output = loaded_workflow.continue_run(run_output)

        print(f"\nStatus: {run_output.status}")
        print(run_output.content)
