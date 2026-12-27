"""Compare a team's default context with an override for a single request."""

from agno.agent import Agent
from agno.team import Team


def get_workshop() -> str:
    return "Paper bridge design, 30 minutes"


coach = Agent(
    name="Coach",
    id="coach",
    role="Use the workshop and audience in context to suggest one activity.",
    model="openai:gpt-6.1-terra",
    add_dependencies_to_context=True,
)

team = Team(
    model="openai:gpt-6.1-terra",
    members=[coach],
    dependencies={"workshop": get_workshop, "audience": "first graders"},
    add_dependencies_to_context=True,
    instructions="""\
Ask the coach to plan the activity for this workshop.
Name the audience in the final suggestion.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    question = "How should we introduce the workshop?"
    team.print_response(question, session_id="school", stream=True)
    team.print_response(
        question,
        session_id="college",
        dependencies={"audience": "engineering students"},
        stream=True,
    )
