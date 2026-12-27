"""Share a German introduction with the Spanish member on the next turn."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team, TeamMode

if __name__ == "__main__":
    german = Agent(
        name="German",
        id="german",
        role="Answer in German.",
        model="openai:gpt-6.1-terra",
    )
    spanish = Agent(
        name="Spanish",
        id="spanish",
        role="Answer in Spanish.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        name="Language desk",
        model="openai:gpt-6.1-terra",
        members=[german, spanish],
        mode=TeamMode.route,
        db=SqliteDb(db_url="sqlite:///:memory:"),
        determine_input_for_members=False,
        add_team_history_to_members=True,
        instructions="""\
Route each message to the specialist for its language.
Let the specialist answer using the history available to them.
""",
    )
    session_id = "language-practice"
    team.print_response("Hallo, ich heiße Mira.", session_id=session_id, stream=True)
    team.print_response("¿Cómo me llamo?", session_id=session_id, stream=True)
