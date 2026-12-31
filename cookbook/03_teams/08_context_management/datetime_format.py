"""Suggest a meeting time using the leader's local date and time."""

from agno.agent import Agent
from agno.team import Team

if __name__ == "__main__":
    scheduler = Agent(
        name="Scheduler",
        model="openai:gpt-6.1-terra",
        role="Suggest meeting times using the date and time provided.",
    )
    team = Team(
        name="Scheduling Team",
        model="openai:gpt-6.1-terra",
        members=[scheduler],
        add_datetime_to_context=True,
        datetime_format="%B %d, %Y %I:%M %p %Z",
        timezone_identifier="America/New_York",
        instructions="When delegating, pass the local date, time and time zone to the Scheduler.",
    )

    team.print_response(
        "Suggest a stand-up 30 minutes from now. Show the current and proposed local time.",
        stream=True,
    )
