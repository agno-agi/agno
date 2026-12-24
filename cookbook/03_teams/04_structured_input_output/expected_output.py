"""Ask a team to turn incident notes into a three-part handoff."""

from agno.agent import Agent
from agno.team import Team

analyst = Agent(
    name="Incident Analyst",
    model="openai:gpt-6.1-terra",
    role="Separate confirmed impact from proposed actions.",
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[analyst],
    instructions="""\
Ask the analyst to review the incident notes.
Use plain language and avoid guessing at the cause.
""",
    expected_output="Three sections titled Summary, Impact and Next Step. Write one sentence per section.",
)

if __name__ == "__main__":
    team.print_response(
        "After a sign-in change, 12% of login attempts failed. "
        "The on-call engineer has prepared a rollback and is waiting for approval.",
        stream=True,
    )
