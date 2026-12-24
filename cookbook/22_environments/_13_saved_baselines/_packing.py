"""Use the same packing tasks and scorer in both baseline writers."""

from agno.agent import Agent
from agno.environments import Environment, Task
from agno.scorer import CodeScorer
from pydantic import BaseModel


class Answer(BaseModel):
    value: int


def exact_value(run, expected):
    return run.content.value == expected


def packing_environment() -> Environment:
    agent = Agent(model="openai:gpt-6.1-terra", output_schema=Answer)
    return Environment(
        name="packing-list",
        agent=agent,
        tasks=(
            Task(
                id="cartons",
                input="How many 6-bottle cartons are needed to pack 25 bottles?",
                expected=5,
            ),
            Task(
                id="total",
                input="How many bottles are in three full 6-bottle cartons?",
                expected=18,
            ),
        ),
        scorer=CodeScorer(exact_value),
    )
