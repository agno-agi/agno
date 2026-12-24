"""Reuse a writing preference in a router, or route edits to a shared task list."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.workflow import Router, Step, StepInput, StepOutput, Workflow


def choose_style(step_input: StepInput, run_context: RunContext) -> str:
    # A request can override the style for this and future questions.
    style = (step_input.additional_data or {}).get("style")
    if style in {"Technical", "Friendly"}:
        run_context.session_state["style"] = style
    return run_context.session_state.get("style", "Welcome")


def welcome(step_input: StepInput) -> StepOutput:
    return StepOutput(content="Choose Technical or Friendly for your next question.")


def assistant() -> Workflow:
    expert = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Explain the concept with a short code example.",
    )
    guide = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Explain the concept with an everyday analogy.",
    )
    return Workflow(
        name="Personal tutor",
        session_id="lesson",
        db=InMemoryDb(),
        session_state={},
        steps=[
            Router(
                name="Choose style",
                selector=choose_style,
                choices=[
                    Step(name="Welcome", executor=welcome),
                    Step(name="Technical", agent=expert),
                    Step(name="Friendly", agent=guide),
                ],
            )
        ],
    )


def route_task(step_input: StepInput, run_context: RunContext) -> str:
    if step_input.input.startswith("Add "):
        return "Add"
    if step_input.input.startswith("Complete ") and run_context.session_state["tasks"]:
        return "Complete"
    return "List"


def add_task(step_input: StepInput, run_context: RunContext) -> StepOutput:
    task = step_input.input.removeprefix("Add ")
    run_context.session_state["tasks"].append(task)
    return StepOutput(content=f"Added {task}")


def complete_task(step_input: StepInput, run_context: RunContext) -> StepOutput:
    task = step_input.input.removeprefix("Complete ")
    tasks = run_context.session_state["tasks"]
    if task not in tasks:
        return StepOutput(content=f"Unknown task: {task}")
    tasks.remove(task)
    return StepOutput(content=f"Completed {task}")


def list_tasks(step_input: StepInput, run_context: RunContext) -> StepOutput:
    return StepOutput(
        content="Pending: " + (", ".join(run_context.session_state["tasks"]) or "none")
    )


def task_list() -> Workflow:
    return Workflow(
        name="Task list",
        db=InMemoryDb(),
        session_id="tasks",
        session_state={"tasks": []},
        steps=[
            Router(
                name="Task action",
                selector=route_task,
                choices=[
                    Step(name="Add", executor=add_task),
                    Step(name="Complete", executor=complete_task),
                    Step(name="List", executor=list_tasks),
                ],
            )
        ],
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tasks", action="store_true", help="Route local task commands instead."
    )
    if parser.parse_args().tasks:
        workflow = task_list()
        for command in ["Add Write", "Add Review", "Complete Write", "List"]:
            print(workflow.run(command).content)
    else:
        workflow = assistant()
        print(workflow.run("Hello").content)
        workflow.print_response(
            "What is a list?", additional_data={"style": "Technical"}, stream=True
        )
        workflow.print_response("What is a tuple?", stream=True)
        workflow.print_response(
            "What is a tuple?", additional_data={"style": "Friendly"}, stream=True
        )
