"""Inspect which parallel estimates reached a pilot decision."""

from agno.agent import Agent
from agno.team import Team, TeamMode
from agno.team.task import load_task_list

market = Agent(
    name="Market analyst",
    id="market",
    model="openai:gpt-6.1-terra",
    role="Compare expected demand with current capacity.",
)
tech = Agent(
    name="Technical analyst",
    id="tech",
    model="openai:gpt-6.1-terra",
    role="Calculate the minimum number of working chargers needed.",
)
finance = Agent(
    name="Cost analyst",
    id="finance",
    model="openai:gpt-6.1-terra",
    role="Compute daily revenue at the stated price, excluding costs.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[market, tech, finance],
    max_iterations=6,
    instructions="""\
Create independent market, technical and cost tasks using the pilot figures.
Use execute_tasks_parallel for all three.
Use the combined results to explain how a broken charger would affect the pilot.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    response = team.run(
        "A charging pilot expects 24 sessions a day at $4 each. "
        "Three chargers can each handle 10 sessions a day. "
        "Can we meet demand if one breaks?"
    )
    for task in load_task_list(response.session_state).tasks:
        print(f"{task.assignee} [{task.status.value}] {task.title}")
    print(response.content)
