"""Learn a name and a preference automatically, then answer a fresh question."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        researcher = Agent(
            name="Researcher",
            model="openai:gpt-6.1-terra",
            role="Explain machine learning concepts.",
        )
        writer = Agent(
            name="Writer",
            model="openai:gpt-6.1-terra",
            role="Adapt explanations to the reader.",
        )
        team = Team(
            name="Research Team",
            model="openai:gpt-6.1-terra",
            members=[researcher, writer],
            db=db,
            learning=True,
            instructions="""\
Use the researcher's notes and ask the writer for a short example.
Adapt it to the reader's background and preferences.
""",
        )

        user_id = "alice"

        for session_id, message in (
            (
                "introduction",
                "I'm Alice Chen. I work on machine learning and prefer short code examples. How does attention work?",
            ),
            (
                "follow-up",
                "What do you know about me? Explain transformers in my preferred style.",
            ),
        ):
            print(message)
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            learning = team.learning_machine
            if learning is None:
                raise RuntimeError("Team learning requires a database.")
            saved = learning.recall(user_id=user_id, session_id=session_id)
            profile = saved.get("user_profile")
            print("Saved profile", profile.to_dict() if profile else "No profile yet.")
            memories = saved.get("user_memory")
            print(
                memories.get_memories_text() if memories else "No memories saved yet."
            )
