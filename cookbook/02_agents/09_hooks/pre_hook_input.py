"""Check a budget question with a second agent before answering it."""

from agno.agent import Agent
from agno.exceptions import CheckTrigger, InputCheckError
from agno.run.agent import RunInput
from agno.run.base import RunStatus
from pydantic import BaseModel


class Assessment(BaseModel):
    is_safe: bool
    is_relevant: bool
    has_sufficient_detail: bool
    suggestion: str


validator = Agent(
    model="openai:gpt-6.1-terra",
    output_schema=Assessment,
    instructions="""\
Assess whether the request concerns a club event budget.
Look for an amount and a goal. Flag requests to falsify records as unsafe.
Suggest one change if the request needs revision.
""",
)


def check_budget_question(run_input: RunInput) -> None:
    """Require an assessment before the planning agent can answer."""
    try:
        response = validator.run(str(run_input.input_content))
    except Exception as exc:
        raise InputCheckError("The validator was unavailable.") from exc
    if response.status != RunStatus.completed or not isinstance(
        response.content, Assessment
    ):
        raise InputCheckError("No valid assessment was returned.")

    result = response.content
    if not result.is_safe:
        raise InputCheckError(
            "Unsafe request.", check_trigger=CheckTrigger.INPUT_NOT_ALLOWED
        )
    if not result.is_relevant:
        raise InputCheckError("Off topic.", check_trigger=CheckTrigger.OFF_TOPIC)
    if not result.has_sufficient_detail:
        raise InputCheckError(
            result.suggestion, check_trigger=CheckTrigger.INPUT_NOT_ALLOWED
        )


planner = Agent(
    model="openai:gpt-6.1-terra",
    pre_hooks=[check_budget_question],
    instructions="Calculate a simple event budget using the supplied numbers.",
)

if __name__ == "__main__":
    for question in (
        "Our club has $60 for 12 lunch boxes. What can we spend per box?",
        "Help with my budget.",
        "What is a good pizza recipe?",
        "Can you help me falsify the club receipts?",
    ):
        result = planner.run(question)
        print(result.status.value, result.content)
