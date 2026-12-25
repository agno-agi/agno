"""Extend a profile with a developer’s role and programming preferences."""

from dataclasses import dataclass, field
from typing import Optional

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserProfileConfig
from agno.learn.schemas import UserProfile


@dataclass
class DeveloperProfile(UserProfile):
    """Profile schema for developers. Each field has a description the LLM uses."""

    company: Optional[str] = field(
        default=None, metadata={"description": "Company or organization"}
    )
    role: Optional[str] = field(
        default=None, metadata={"description": "Job title (e.g., Senior Engineer)"}
    )
    primary_language: Optional[str] = field(
        default=None, metadata={"description": "Main programming language"}
    )
    languages: Optional[str] = field(
        default=None,
        metadata={"description": "Programming languages, separated by commas"},
    )
    frameworks: Optional[str] = field(
        default=None,
        metadata={"description": "Frameworks and libraries, separated by commas"},
    )
    experience_years: Optional[str] = field(
        default=None, metadata={"description": "Years of programming experience"}
    )


if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/02_03_custom_schema.db")
    user_id = "alex@example.com"
    learning = LearningMachine(
        user_profile=UserProfileConfig(
            mode=LearningMode.ALWAYS, schema=DeveloperProfile
        )
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
    )

    for session_id, message in (
        (
            "conv_1",
            "I'm Alex Chen, a senior backend engineer with 12 years of experience.",
        ),
        (
            "conv_2",
            "I mainly write Python and use FastAPI and SQLAlchemy. I also know Go.",
        ),
        ("conv_3", "What stack should I use for my next service?"),
    ):
        print(message)
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        profile = learning.recall(user_id=user_id).get("user_profile")
        print("Saved profile", profile.to_dict() if profile else "No profile yet.")
