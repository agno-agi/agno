"""Await a team's plan, draft and review without blocking the caller."""

import asyncio

from agno.agent import Agent
from agno.team import Team, TeamMode

planner = Agent(
    name="Planner",
    id="planner",
    model="openai:gpt-6.1-terra",
    role="Outline the new engineer's first week.",
)
executor = Agent(
    name="Checklist writer",
    id="executor",
    model="openai:gpt-6.1-terra",
    role="Turn the plan into tasks with clear owners.",
)
reviewer = Agent(
    name="Reviewer",
    id="reviewer",
    model="openai:gpt-6.1-terra",
    role="Check that every item has an owner and a visible result.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[planner, executor, reviewer],
    max_iterations=6,
    instructions="""\
Create and execute a planning task. Pass the completed plan to Checklist writer.
Then give Reviewer the checklist in a new task.
Return the revised checklist after all three tasks finish.
""",
    show_members_responses=True,
)


async def main() -> None:
    response = await team.arun(
        "Create a five-step onboarding checklist for a new engineer joining a small "
        "team."
    )
    print(response.content)


if __name__ == "__main__":
    asyncio.run(main())
