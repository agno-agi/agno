"""Save and load review settings. Add --run condition, loop or router for an interactive run."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.workflow import (
    Condition,
    HumanReview,
    Loop,
    OnReject,
    Router,
    Step,
    StepInput,
    StepOutput,
    Workflow,
    get_workflow_by_id,
)

db = SqliteDb(
    db_file="tmp/save_hitl_condition_loop_router.db",
    id="save_hitl_condition_loop_router-db",
)

analysis_agent = Agent(
    id="hitl-analyst",
    name="Analyst",
    model="openai:gpt-6.1-terra",
    instructions="Perform detailed data analysis.",
)

summary_agent = Agent(
    id="hitl-summarizer",
    name="Summarizer",
    model="openai:gpt-6.1-terra",
    instructions="Provide a quick summary of the data.",
)

research_agent = Agent(
    id="hitl-researcher",
    name="Researcher",
    model="openai:gpt-6.1-terra",
    instructions="Research the given topic thoroughly.",
)

writer_agent = Agent(
    id="hitl-writer",
    name="Writer",
    model="openai:gpt-6.1-terra",
    instructions="Write a report from the findings.",
)


def refine_analysis(step_input: StepInput) -> StepOutput:
    """One iteration of analysis refinement."""
    return StepOutput(content="Refinement iteration complete. Quality improved.")


registry = Registry(
    name="HITL Components Registry",
    agents=[analysis_agent, summary_agent, research_agent, writer_agent],
    functions=[refine_analysis],
    dbs=[db],
)


condition_workflow = Workflow(
    name="HITL Condition Workflow",
    description="User decides between detailed analysis or quick summary",
    steps=[
        Condition(
            name="AnalysisDepth",
            description="User chooses analysis depth",
            evaluator=True,
            steps=[Step(name="DetailedAnalysis", agent=analysis_agent)],
            else_steps=[Step(name="QuickSummary", agent=summary_agent)],
            human_review=HumanReview(
                requires_confirmation=True,
                confirmation_message="Perform detailed analysis? (No = quick summary)",
                on_reject=OnReject.else_branch,
            ),
        ),
        Step(name="FinalReport", agent=writer_agent),
    ],
    db=db,
)

loop_workflow = Workflow(
    name="HITL Loop Workflow",
    description="User confirms before starting refinement loop",
    steps=[
        Step(name="InitialAnalysis", agent=analysis_agent),
        Loop(
            name="RefinementLoop",
            description="Iterative refinement (user confirms to start)",
            steps=[Step(name="Refine", executor=refine_analysis)],
            max_iterations=3,
            human_review=HumanReview(
                requires_confirmation=True,
                confirmation_message="Start iterative refinement? This runs up to 3 iterations.",
                on_reject=OnReject.skip,
            ),
        ),
        Step(name="WriteReport", agent=writer_agent),
    ],
    db=db,
)

router_workflow = Workflow(
    name="HITL Router Workflow",
    description="User selects which processing routes to execute",
    steps=[
        Router(
            name="ProcessingRouter",
            description="User picks which steps to run",
            choices=[
                Step(name="Research", agent=research_agent),
                Step(name="Analysis", agent=analysis_agent),
                Step(name="Summary", agent=summary_agent),
            ],
            human_review=HumanReview(
                requires_user_input=True,
                user_input_message="Select which processing steps to run:",
                allow_multiple_selections=True,
            ),
        ),
        Step(name="WriteReport", agent=writer_agent),
    ],
    db=db,
)


def save_and_load(workflow: Workflow) -> Workflow:
    version = workflow.save(db=db)
    if version is None:
        raise RuntimeError(f"Could not save {workflow.name}.")
    loaded = get_workflow_by_id(
        db=db, id=workflow.id, version=version, registry=registry, strict=True
    )
    if loaded is None:
        raise RuntimeError(f"Could not reload {workflow.name}.")
    for step in loaded.steps:
        review = step.human_review
        if review and (review.requires_confirmation or review.requires_user_input):
            print(f"{loaded.name} v{version} / {step.name}")
            if review.requires_confirmation:
                print(review.confirmation_message, review.on_reject)
            else:
                print(review.user_input_message, review.allow_multiple_selections)
    return loaded


def run_workflow(loaded: Workflow, input_text: str):
    """Run a loaded workflow with interactive HITL handling."""
    print("\nRunning workflow...")
    run_output = loaded.run(input_text)

    while run_output.is_paused:
        # Handle confirmations
        for req in run_output.steps_requiring_confirmation:
            print(f"\n[HITL] {req.step_name}: {req.confirmation_message}")
            choice = input("Confirm? (yes/no): ").strip().lower()
            if choice in ("yes", "y"):
                req.confirm()
            else:
                req.reject()

        # Handle router route selections
        for req in run_output.steps_requiring_route:
            print(f"\n[HITL] {req.step_name}: {req.user_input_message}")
            if req.available_choices:
                for i, choice in enumerate(req.available_choices, 1):
                    print(f"  {i}. {choice}")
                choices = req.available_choices
                while True:
                    numbers = input(
                        "Select one or more numbers, separated by commas: "
                    ).split(",")
                    try:
                        indexes = [int(number) - 1 for number in numbers]
                    except ValueError:
                        continue
                    if all(0 <= index < len(choices) for index in indexes):
                        req.select(*(choices[index] for index in indexes))
                        break
        run_output = loaded.continue_run(run_output)

    print(f"\nStatus: {run_output.status}")
    print(f"Output:\n{run_output.content}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run",
        choices=["condition", "loop", "router"],
        help="Run a restored workflow with OpenAI.",
    )
    args = parser.parse_args()
    condition = save_and_load(condition_workflow)
    loop = save_and_load(loop_workflow)
    router = save_and_load(router_workflow)
    if args.run == "condition":
        run_workflow(
            condition, "Sales rose from 120 to 150 subscriptions last quarter."
        )
    elif args.run == "loop":
        run_workflow(loop, "Optimize marketing strategy for a local bakery.")
    elif args.run == "router":
        run_workflow(router, "Evaluate a second location for a local bakery.")
