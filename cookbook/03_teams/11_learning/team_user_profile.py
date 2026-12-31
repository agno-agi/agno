"""Use a saved profile to greet a reader in a new session."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserProfileConfig
from agno.team import Team

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        researcher = Agent(
            name="Researcher",
            model="openai:gpt-6.1-terra",
            role="Collect relevant examples.",
        )
        writer = Agent(
            name="Writer", model="openai:gpt-6.1-terra", role="Write a short greeting."
        )
        learning = LearningMachine(
            user_profile=UserProfileConfig(mode=LearningMode.ALWAYS)
        )
        team = Team(
            name="Content Team",
            model="openai:gpt-6.1-terra",
            members=[researcher, writer],
            db=db,
            learning=learning,
            instructions="""\
Ask the writer for a greeting using the reader's preferred name.
Use only the profile details the reader has provided.
""",
        )

        user_id = "marcus"

        for session_id, message in (
            (
                "introduction",
                "I'm Marcus Lee, a DevOps engineer. Please call me Marc. I work with Kubernetes.",
            ),
            ("follow-up", "How would you greet me? Use my preferred name."),
        ):
            print(message)
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            saved = learning.recall(user_id=user_id, session_id=session_id)
            profile = saved.get("user_profile")
            print("Saved profile", profile.to_dict() if profile else "No profile yet.")
