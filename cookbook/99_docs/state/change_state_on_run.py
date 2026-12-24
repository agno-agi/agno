"""Pass a profile once and retrieve it on the next turn of the same session."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        instructions="""The user's name is {user_name}. Their age is {age}.
Use only this profile to answer the question.""",
    )

    for user_id, name, age in [("user-1", "Maya", 30), ("user-2", "Leo", 25)]:
        session_id = f"{user_id}-profile"
        first = agent.run(
            "What's my name?",
            user_id=user_id,
            session_id=session_id,
            session_state={"user_name": name, "age": age},
        )
        first.raise_for_status()
        # The follow-up loads the profile from SQLite.
        follow_up = agent.run("How old am I?", user_id=user_id, session_id=session_id)
        follow_up.raise_for_status()
        print(user_id, first.content, follow_up.content)
