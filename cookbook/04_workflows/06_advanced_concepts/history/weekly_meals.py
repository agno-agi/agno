"""Use the same prior meal plans in a Python step and an agent step."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, StepInput, StepOutput, Workflow


def check_plans(step_input: StepInput) -> StepOutput:
    history = step_input.get_workflow_history_context(num_runs=2)
    print("Earlier plans:", history or "None yet")
    if history:
        return StepOutput(
            content=f"Suggest a different meal. Request: {step_input.input}"
        )
    return StepOutput(content=f"Plan the first meal. Request: {step_input.input}")


if __name__ == "__main__":
    chef = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Suggest a single dinner and its main ingredients.
Follow the preferences from previous requests and avoid repeating a meal.
""",
    )
    planner = Workflow(
        name="Weekly meals",
        db=InMemoryDb(),
        add_workflow_history_to_steps=True,
        num_history_runs=2,
        steps=[
            check_plans,
            Step(name="Dinner", agent=chef, num_history_runs=2, max_retries=0),
        ],
    )
    for request in ("I prefer vegetarian dinners.", "What can I make with rice?"):
        result = planner.run(request, session_id="dinners")
        result.raise_for_status()
        print("New plan:", result.content)
