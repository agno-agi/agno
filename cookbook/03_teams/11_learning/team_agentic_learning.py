"""Let a team choose when to save product milestones with a memory tool."""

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
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        planner = Agent(
            name="Planner", model="openai:gpt-6.1-terra", role="Draft a launch plan."
        )
        coordinator = Agent(
            name="Coordinator",
            model="openai:gpt-6.1-terra",
            role="Check the order of milestones.",
        )
        learning = LearningMachine(
            user_profile=UserProfileConfig(),
            user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
        )
        team = Team(
            name="Project Team",
            model="openai:gpt-6.1-terra",
            members=[planner, coordinator],
            db=db,
            learning=learning,
            instructions="""\
Use update_user_memory when asked to save launch dates.
Give the planner the saved milestones and ask the coordinator to check their order.
""",
        )

        user_id = "launch"

        for session_id, message in (
            (
                "introduction",
                "I'm Sam. Save these launch dates. Beta on March 15, marketing on March 20 and release on April 1.",
            ),
            ("follow-up", "What milestones did we agree on? Give me a timeline."),
        ):
            print(message)
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            saved = learning.recall(user_id=user_id, session_id=session_id)
            print("Tools used", [tool.tool_name for tool in result.tools or []])
            memories = saved.get("user_memory")
            print(
                memories.get_memories_text() if memories else "No memories saved yet."
            )
