"""Compare what a team saves with what its leader sees on the next turn."""

from os import getenv
from uuid import uuid4

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.models.openai import OpenAIResponses
from agno.team import Team


def compare(db: PostgresDb, include_history: bool) -> None:
    # Keep the provider from continuing a previous response outside the team history.
    team = Team(
        name="Planetarium",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[
            Agent(
                name="Astronomer",
                model="openai:gpt-6.1-terra",
                instructions="Give one short fact about the requested planet.",
            )
        ],
        instructions="""\
Ask the astronomer for planet facts. Answer questions about our conversation yourself.
If you cannot see which planet we chose, say so instead of guessing.
""",
        db=db,
        add_history_to_context=include_history,
        num_history_runs=3,
    )
    session_id = uuid4().hex
    print("Include history:", include_history)
    for question in ("Tell me a fact about Neptune.", "Which planet did I choose?"):
        answer = team.run(question, session_id=session_id)
        answer.raise_for_status()
        print(answer.content)
    print("Saved messages:", len(team.get_chat_history(session_id=session_id)))


if __name__ == "__main__":
    database = PostgresDb(
        db_url=getenv("TEAM_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
        session_table="sessions",
    )
    compare(database, include_history=False)
    compare(database, include_history=True)
