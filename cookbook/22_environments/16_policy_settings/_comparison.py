"""Compare two reasoning budgets while keeping the tasks and scorer fixed."""

from agno.agent import Agent
from agno.environments import Environment, EnvironmentRunResult, Task, run_rollouts
from agno.models.openai import OpenAIResponses
from agno.scorer import CodeScorer
from pydantic import BaseModel


class Answer(BaseModel):
    value: int


def exact_value(run, expected):
    return run.content.value == expected


def compare_effort() -> tuple[EnvironmentRunResult, EnvironmentRunResult]:
    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", reasoning_effort="low"),
        output_schema=Answer,
    )
    env = Environment(
        name="shipment-planning",
        agent=agent,
        tasks=(
            Task(
                id="trucks",
                input="Pack 253 boxes on pallets of up to 12 boxes. Each truck takes 7 pallets. How many trucks do you need?",
                expected=4,
            ),
            Task(
                id="leftover",
                input="Split 245 boxes equally among 12 stores. How many boxes are left over?",
                expected=5,
            ),
        ),
        scorer=CodeScorer(exact_value),
    )
    low = run_rollouts(env, k=2)
    high = run_rollouts(
        env, k=2, model=OpenAIResponses(id="gpt-6.1-terra", reasoning_effort="high")
    )
    return low, high
