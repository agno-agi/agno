"""Use the current session's name and age in team instructions."""

from agno.db.in_memory import InMemoryDb
from agno.team import Team


def introduce(team: Team, user_id: str, name: str, age: int) -> None:
    session_id = f"intro-{user_id}"
    first = team.run(
        "What is my name?",
        user_id=user_id,
        session_id=session_id,
        session_state={"user_name": name, "age": age},
    )
    first.raise_for_status()
    print(first.content)

    # The second turn loads the values stored for this session.
    second = team.run("How old am I?", user_id=user_id, session_id=session_id)
    second.raise_for_status()
    print(second.content)


if __name__ == "__main__":
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[],
        db=InMemoryDb(),
        instructions="""\
You are speaking to {user_name}, who is {age} years old.
Answer the question using only this information.
""",
    )
    introduce(team, "user-1", "John", 30)
    introduce(team, "user-2", "Jane", 25)
