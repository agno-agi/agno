"""Inspect which model each member gets before asking the team to write a brief."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.team import Team

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run",
        action="store_true",
        help="Ask the team for an update after inspecting the models.",
    )
    args = parser.parse_args()
    researcher = Agent(name="Researcher", role="Find the important facts in the notes.")
    writer = Agent(name="Writer", role="Write a two-sentence update.")
    editor = Agent(
        name="Editor", model="openai:gpt-5.4-mini", role="Check the update for clarity."
    )
    analyst = Agent(name="Analyst", role="Calculate the change in signups.")
    analysis = Team(
        name="Analysis",
        model="openai:gpt-5-mini",
        members=[analyst],
        instructions="Ask Analyst to calculate the difference.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[researcher, writer, editor, analysis],
        instructions="""\
Ask Researcher for the facts and Analysis for the change.
Give both to Writer. Ask Editor to check the update.
""",
    )
    team.initialize_team()
    for member in (researcher, writer, editor, analyst):
        if member.model:
            print(member.name, member.model.id)
    if args.run:
        result = team.run(
            "Report on our workshop. Signups rose from 20 to 30 this week."
        )
        result.raise_for_status()
        print(result.content)
