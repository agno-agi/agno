"""Review a weather lookup before a team member runs the sample tool."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team
from agno.tools import tool


@tool(requires_confirmation=True)
def get_forecast(city: str) -> str:
    """Look up a sample forecast."""
    return f"Sample forecast for {city}: cloudy, 21 degrees Celsius."


if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/team_decisions.db")
    assistant = Agent(
        id="weather",
        name="Weather Assistant",
        model="openai:gpt-6.1-terra",
        tools=[get_forecast],
        instructions="""\
Use get_forecast for the requested city.
If the caller declines, stop without guessing the forecast.
""",
        db=db,
        telemetry=False,
    )
    team = Team(
        name="Weather Team",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        db=db,
        telemetry=False,
        instructions="""\
Delegate the forecast to the Weather Assistant.
Report the result or rejection without retrying.
""",
    )

    result = team.run("What is the sample forecast for Tokyo?")
    if result.is_paused:
        for requirement in result.active_requirements:
            call = requirement.tool_execution
            if not requirement.needs_confirmation or not call:
                raise RuntimeError("Expected a tool confirmation.")
            print(requirement.member_agent_name, call.tool_name, call.tool_args)
            if input("Look up this sample forecast? [y/N] ").strip().lower() == "y":
                requirement.confirm()
                print("Approved.")
            else:
                requirement.reject(note="The user declined the weather lookup.")
                print("Declined.")
        result = team.continue_run(result)
    else:
        print("No pause requested.")

    result.raise_for_status()
    for member in result.member_responses:
        member.raise_for_status()
    print(result.content)
