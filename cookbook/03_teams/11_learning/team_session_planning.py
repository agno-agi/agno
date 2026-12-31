"""Follow a release plan as the team completes each review."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, SessionContextConfig, UserProfileConfig
from agno.team import Team

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/learning.db")) as db,
    ):
        devops_engineer = Agent(
            name="DevOps Engineer",
            model="openai:gpt-6.1-terra",
            role="Plan staging and rollout steps.",
        )
        security_reviewer = Agent(
            name="Security Reviewer",
            model="openai:gpt-6.1-terra",
            role="Review the release checklist.",
        )
        learning = LearningMachine(
            user_profile=UserProfileConfig(),
            session_context=SessionContextConfig(enable_planning=True),
        )
        team = Team(
            name="Release Team",
            model="openai:gpt-6.1-terra",
            members=[devops_engineer, security_reviewer],
            db=db,
            learning=learning,
            instructions="""\
Use the engineers' recommendations to suggest one next step.
Only mark steps complete when the user confirms them. Do not perform a deployment.
""",
        )

        user_id = "diana"
        session_id = "release"
        for message in (
            "I'm Diana. Plan our v2 launch in three steps. Check staging, review security and roll out.",
            "Staging passed. What should our security review cover?",
            "The security review passed. How should we roll out?",
        ):
            print(message)
            result = team.run(message, user_id=user_id, session_id=session_id)
            result.raise_for_status()
            print(result.content)
            saved = learning.recall(user_id=user_id, session_id=session_id)
            context = saved.get("session_context")
            print(context.get_context_text() if context else "No session summary yet.")
