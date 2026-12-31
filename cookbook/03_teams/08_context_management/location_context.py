"""Plan a local outing with a timezone and an optional IP location lookup."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.team import Team

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--detect",
        action="store_true",
        help="Send your public IP to IP location services (one request uses plain HTTP) and include the result in the prompt.",
    )
    args = parser.parse_args()
    planner = Agent(
        name="Planner",
        model="openai:gpt-6.1-terra",
        role="Propose a short walk for the city and time supplied.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[planner],
        add_location_to_context=args.detect,
        add_datetime_to_context=True,
        timezone_identifier="America/Chicago",
        instructions="""\
Pass the city and current Chicago time to Planner.
Label all times in Chicago time and avoid claims about live conditions.
""",
    )
    question = "Suggest a walk for me in Chicago."
    if args.detect:
        question = "Suggest a walk near my approximate location. If unavailable, ask me for a city."
    result = team.run(question)
    result.raise_for_status()
    print(result.content)
