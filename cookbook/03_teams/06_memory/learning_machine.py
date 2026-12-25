"""Let the leader save a name and a writing preference in separate stores."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import (
    LearningMachine,
    LearningMode,
    UserMemoryConfig,
    UserProfileConfig,
)
from agno.team import Team

if __name__ == "__main__":
    writer = Agent(
        name="Writer",
        model="openai:gpt-6.1-terra",
        role="Tailor the greeting to the supplied name and style.",
    )
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        learning = LearningMachine(
            user_profile=UserProfileConfig(mode=LearningMode.AGENTIC),
            user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
        )
        team = Team(
            model="openai:gpt-6.1-terra",
            members=[writer],
            db=db,
            learning=learning,
            instructions="""\
Use update_profile for a name and update_user_memory for a response preference.
Give Writer the saved details when asked for a greeting.
""",
        )
        user_id = "reader"
        for session_id, message in (
            ("intro", "Remember that I'm Alex Chen. I prefer short bullet points."),
            ("greeting", "Greet me and suggest two books in my preferred style."),
        ):
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            print("Tools:", [call.tool_name for call in result.tools or []])
            saved = learning.recall(user_id=user_id)
            profile = saved.get("user_profile")
            memories = saved.get("user_memory")
            print(profile.to_dict() if profile else "No profile yet.")
            print(
                memories.get_memories_text()
                if memories
                else "No preferences saved yet."
            )
