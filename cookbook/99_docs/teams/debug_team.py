"""Trace a delegation and try follow-up questions in the terminal."""

from argparse import ArgumentParser
from contextlib import closing

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cli", action="store_true", help="Ask more questions. Type exit to stop."
    )
    args = parser.parse_args()

    schedule = Agent(
        id="schedule",
        name="Scheduler",
        role="Answer questions about the event timetable.",
        instructions="The demo workshop starts at 10 am and ends at noon.",
        model="openai:gpt-6.1-terra",
    )
    venue = Agent(
        id="venue",
        name="Venue guide",
        role="Answer questions about the venue.",
        instructions="The demo workshop is in the library, room 12.",
        model="openai:gpt-6.1-terra",
    )
    with closing(SqliteDb(db_url="sqlite:///:memory:")) as db:
        team = Team(
            model="openai:gpt-6.1-terra",
            members=[schedule, venue],
            db=db,
            add_history_to_context=True,
            num_history_runs=3,
            debug_mode=True,
            show_members_responses=True,
            instructions="""\
Delegate each question to the specialist with the relevant facts.
Once the specialist answers, respond to the user.
""",
        )
        question = "When does the workshop start?"
        if args.cli:
            team.cli_app(input=question, session_id="workshop", stream=True, emoji="")
        else:
            result = team.run(question)
            result.raise_for_status()
            print(result.content)
            if result.metrics:
                print("Total tokens:", result.metrics.total_tokens)
