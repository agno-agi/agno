"""Restore a confirmation prompt and use --run to approve or skip the processing step."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.workflow import HumanReview, OnReject, Step, Workflow, get_workflow_by_id

db = SqliteDb(
    db_file="tmp/save_hitl_confirmation_steps.db", id="save_hitl_confirmation_steps-db"
)

research_agent = Agent(
    id="hitl-confirm-researcher",
    name="Researcher",
    model="openai:gpt-6.1-terra",
    instructions="Research the given topic and provide key findings.",
)

processor_agent = Agent(
    id="hitl-confirm-processor",
    name="Processor",
    model="openai:gpt-6.1-terra",
    instructions="Process and validate the research data.",
)

writer_agent = Agent(
    id="hitl-confirm-writer",
    name="Writer",
    model="openai:gpt-6.1-terra",
    instructions="Write a summary report from processed research.",
)

registry = Registry(
    name="HITL Confirmation Registry",
    agents=[research_agent, processor_agent, writer_agent],
    dbs=[db],
)

workflow = Workflow(
    name="HITL Confirmation Workflow",
    description="Workflow with step-level confirmation before processing",
    steps=[
        Step(
            name="Research",
            description="Gather research data",
            agent=research_agent,
        ),
        Step(
            name="ProcessData",
            description="Process and validate research (requires confirmation)",
            agent=processor_agent,
            human_review=HumanReview(
                requires_confirmation=True,
                confirmation_message="Research complete. Ready to process data. Proceed?",
                on_reject=OnReject.skip,
            ),
        ),
        Step(
            name="WriteReport",
            description="Generate final report",
            agent=writer_agent,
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
        if step.human_review and step.human_review.requires_confirmation:
            review = step.human_review
            print(review.confirmation_message, review.on_reject)
    if args.run:
        run_output = loaded_workflow.run("Benefits of renewable energy")

        # Handle HITL pause
        while run_output.is_paused:
            for requirement in run_output.steps_requiring_confirmation:
                print(f"\n[HITL] Step '{requirement.step_name}' requires confirmation")
                print(f"[HITL] {requirement.confirmation_message}")

                user_input = input("\nContinue? (yes/no): ").strip().lower()

                if user_input in ("yes", "y"):
                    requirement.confirm()
                    print("[HITL] Confirmed")
                else:
                    requirement.reject()
                    print("[HITL] Rejected - step will be skipped")

            run_output = loaded_workflow.continue_run(run_output)

        print(f"\nStatus: {run_output.status}")
        print(f"Output:\n{run_output.content}")
