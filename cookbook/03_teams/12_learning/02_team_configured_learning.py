"""Compare automatic profile and session updates with a memory saved by a tool."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import (
    LearningMachine,
    LearningMode,
    SessionContextConfig,
    UserMemoryConfig,
    UserProfileConfig,
)
from agno.team import Team

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        data_analyst = Agent(
            name="Data Analyst",
            model="openai:gpt-6.1-terra",
            role="Estimate staffing needs.",
        )
        strategy_advisor = Agent(
            name="Strategy Advisor",
            model="openai:gpt-6.1-terra",
            role="Plan engineering hiring.",
        )
        learning = LearningMachine(
            user_profile=UserProfileConfig(mode=LearningMode.ALWAYS),
            user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
            session_context=SessionContextConfig(mode=LearningMode.ALWAYS),
        )
        team = Team(
            name="Advisory Team",
            model="openai:gpt-6.1-terra",
            members=[data_analyst, strategy_advisor],
            db=db,
            learning=learning,
            instructions="""\
When asked to remember staffing numbers, call update_user_memory.
Ask the analyst to estimate the gap and the advisor to recommend a hiring strategy.
""",
        )

        user_id = "bob"

        for session_id, message in (
            (
                "introduction",
                "I'm Bob, VP of Engineering. Remember that we need to grow from 50 to 100 engineers. How many hires is that?",
            ),
            ("follow-up", "Use our hiring target to suggest a recruiting strategy."),
        ):
            print(message)
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            saved = learning.recall(user_id=user_id, session_id=session_id)
            print("Tools used", [tool.tool_name for tool in result.tools or []])
            profile = saved.get("user_profile")
            print("Saved profile", profile.to_dict() if profile else "No profile yet.")
            memories = saved.get("user_memory")
            print(
                memories.get_memories_text() if memories else "No memories saved yet."
            )
            context = saved.get("session_context")
            print(context.get_context_text() if context else "No session summary yet.")
