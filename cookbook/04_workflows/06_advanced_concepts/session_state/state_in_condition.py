"""Greet a customer once per support session, then answer each question."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.workflow import Condition, Step, StepInput, StepOutput, Workflow


def needs_greeting(step_input: StepInput, run_context: RunContext) -> bool:
    return not run_context.session_state["greeted"]


def first_visit(step_input: StepInput, run_context: RunContext) -> StepOutput:
    run_context.session_state["greeted"] = True
    return StepOutput(content=f"Welcome the customer, then answer: {step_input.input}")


def returning_visit(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Skip the greeting and answer: {step_input.input}")


if __name__ == "__main__":
    assistant = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Help customers prepare files for printing.
Follow the greeting instruction and keep each answer under three sentences.
""",
    )
    workflow = Workflow(
        name="Print shop",
        db=InMemoryDb(),
        session_state={"greeted": False},
        steps=[
            Condition(
                name="First visit",
                evaluator=needs_greeting,
                steps=[Step(name="Welcome", executor=first_visit)],
                else_steps=[Step(name="Continue", executor=returning_visit)],
            ),
            Step(name="Answer", agent=assistant),
        ],
    )

    workflow.print_response(
        "How do I prepare a flyer?", session_id="order-42", stream=True
    )
    workflow.print_response(
        "What is a bleed margin?", session_id="order-42", stream=True
    )
