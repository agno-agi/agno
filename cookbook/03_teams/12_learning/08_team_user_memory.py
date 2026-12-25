"""Recall a business constraint before recommending a metric."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserMemoryConfig
from agno.team import Team

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        analyst = Agent(
            name="Analyst",
            model="openai:gpt-6.1-terra",
            role="Identify relevant business metrics.",
        )
        advisor = Agent(
            name="Advisor",
            model="openai:gpt-6.1-terra",
            role="Suggest a follow-up experiment.",
        )
        learning = LearningMachine(
            user_memory=UserMemoryConfig(mode=LearningMode.ALWAYS)
        )
        team = Team(
            name="Strategy Team",
            model="openai:gpt-6.1-terra",
            members=[analyst, advisor],
            db=db,
            learning=learning,
            instructions="""\
Use the analyst's findings to explain one metric.
Ask the advisor for an experiment that addresses the user's constraint.
""",
        )

        user_id = "founder"

        for session_id, message in (
            (
                "introduction",
                "Our startup has $50,000 in monthly recurring revenue and 15% monthly growth. Customer acquisition costs are too high. What should we investigate?",
            ),
            (
                "follow-up",
                "Which metric should we improve first, and what experiment would you run?",
            ),
        ):
            print(message)
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            saved = learning.recall(user_id=user_id, session_id=session_id)
            memories = saved.get("user_memory")
            print(
                memories.get_memories_text() if memories else "No memories saved yet."
            )
