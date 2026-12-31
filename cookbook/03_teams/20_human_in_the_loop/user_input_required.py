"""Pause a team to collect a destination and budget for a sample trip."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team
from agno.tools import tool


@tool(requires_user_input=True, user_input_fields=["destination", "budget"])
def plan_trip(destination: str, budget: str) -> str:
    """Prepare a trip brief from the user's choices."""
    return f"Sample trip to {destination} with a budget of {budget}."


if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/team_decisions.db")
    assistant = Agent(
        id="planner",
        name="Trip Planner",
        model="openai:gpt-6.1-terra",
        tools=[plan_trip],
        instructions="""\
Call plan_trip once to collect the destination and budget.
Use the returned brief to suggest one activity. Never make reservations.
""",
        db=db,
        telemetry=False,
    )
    team = Team(
        name="Travel Team",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        db=db,
        telemetry=False,
        instructions="""\
Delegate the trip request to the Trip Planner.
Summarize the returned brief and suggestion.
""",
    )

    result = team.run("Help me plan a fictional weekend trip.")
    if result.is_paused:
        for requirement in result.active_requirements:
            if not requirement.needs_user_input or not requirement.user_input_schema:
                raise RuntimeError("Expected an input request.")
            print(requirement.member_agent_name, "needs fictional sample data.")
            answers = {}
            for field in requirement.user_input_schema:
                value = input(f"{field.name}: ").strip()
                if not value:
                    raise SystemExit("Stopped without submitting an empty answer.")
                answers[field.name] = value
            requirement.provide_user_input(answers)
        result = team.continue_run(result)
    else:
        print("No pause requested.")

    result.raise_for_status()
    for member in result.member_responses:
        member.raise_for_status()
    print(result.content)
