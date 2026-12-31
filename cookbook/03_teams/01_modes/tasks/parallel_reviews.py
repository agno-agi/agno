"""Run three independent reviews of one architecture in parallel."""

from agno.agent import Agent
from agno.team import Team, TeamMode

frontend = Agent(
    name="Frontend reviewer",
    id="frontend",
    model="openai:gpt-6.1-terra",
    role="Identify a user experience issue and a possible fix.",
)
backend = Agent(
    name="Backend reviewer",
    id="backend",
    model="openai:gpt-6.1-terra",
    role="Check the consistency of the API and database during retries.",
)
operations = Agent(
    name="Operations reviewer",
    id="operations",
    model="openai:gpt-6.1-terra",
    role="Suggest an alert that catches a failed deployment.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[frontend, backend, operations],
    max_iterations=6,
    instructions="""\
Create three independent tasks, one for each reviewer, with the same design.
Run all three together with execute_tasks_parallel.
Wait for all three reviews and return a checklist for the release.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "Review our checkout. A React form posts to FastAPI, which writes to "
        "PostgreSQL. We deploy a Docker image on every merge.",
        stream=True,
    )
