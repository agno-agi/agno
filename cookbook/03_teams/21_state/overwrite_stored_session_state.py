"""Compare the stored state before and after replacing it in one session."""

from contextlib import closing

from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    with closing(SqliteDb(db_url="sqlite:///:memory:")) as db:
        team = Team(
            model="openai:gpt-6.1-terra",
            members=[],
            db=db,
            session_id="shopping",
            add_session_state_to_context=True,
            overwrite_db_session_state=True,
        )
        question = "Which shopping details can you see in the current state?"
        first = team.run(question, session_state={"shopping_list": ["potatoes"]})
        first.raise_for_status()
        print(first.content)
        print("First state:", team.get_session_state())

        second = team.run(question, session_state={"pickup_time": "4 pm"})
        second.raise_for_status()
        print(second.content)
        print("Replacement state:", team.get_session_state())
