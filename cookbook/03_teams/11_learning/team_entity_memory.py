"""Track a project across two sessions and inspect its updated facts."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import (
    EntityMemoryConfig,
    LearningMachine,
    LearningMode,
    UserProfileConfig,
)
from agno.team import Team

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        project_manager = Agent(
            name="Project Manager",
            model="openai:gpt-6.1-terra",
            role="Report project risks.",
        )
        technical_lead = Agent(
            name="Technical Lead",
            model="openai:gpt-6.1-terra",
            role="Suggest ways to reduce scope.",
        )
        learning = LearningMachine(
            user_profile=UserProfileConfig(),
            entity_memory=EntityMemoryConfig(mode=LearningMode.AGENTIC),
        )
        team = Team(
            name="Engineering Leadership",
            model="openai:gpt-6.1-terra",
            members=[project_manager, technical_lead],
            db=db,
            learning=learning,
            instructions="""\
Use remember_about to record facts about Atlas under the project category.
Ask the project manager and technical lead to assess the latest status.
""",
        )

        user_id = "carol"

        for session_id, message in (
            (
                "introduction",
                "I'm Carol. Remember project Atlas. Dave leads this backend rewrite and it's behind schedule. What should I prioritize?",
            ),
            (
                "follow-up",
                "Atlas is back on track after a scope cut. Record this update and tell me who leads the project.",
            ),
        ):
            print(message)
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            saved = learning.recall(
                user_id=user_id, session_id=session_id, message="Atlas"
            )
            print("Tools used", [tool.tool_name for tool in result.tools or []])
            memory = saved.get("entity_memory")
            entities = (memory or {}).get("entities", [])
            if not entities:
                print("No project recorded yet.")
            for entity in entities:
                print(entity.get_context_text())
