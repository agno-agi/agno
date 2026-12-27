"""Read sprint metrics inside a team tool and share only the result."""

from agno.agent import Agent
from agno.run import RunContext
from agno.team import Team


def completion_rate(run_context: RunContext) -> str:
    """Return the percentage of planned items finished this sprint."""
    metrics = run_context.dependencies or {}
    planned = metrics.get("planned")
    completed = metrics.get("completed")
    if not planned or completed is None:
        return "No completion rate is available."
    return f"Completed {completed / planned:.0%} of the plan."


reviewer = Agent(
    name="Reviewer",
    id="reviewer",
    model="openai:gpt-6.1-terra",
    role="Suggest one question to ask at the sprint retrospective.",
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[reviewer],
    tools=[completion_rate],
    instructions="""\
Call completion_rate first. Give the reviewer the result.
Report the rate and the reviewer's question.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    response = team.run(
        "How did this sprint go?",
        dependencies={"planned": 20, "completed": 15},
    )
    response.raise_for_status()
    print(response.content)
