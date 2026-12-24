"""Extend the default name fields with a developer's role and programming preferences."""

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


db = SqliteDb(db_file="tmp/learning/02_03_custom_schema.db")

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    learning=LearningMachine(
        user_profile=UserProfileConfig(
            mode=LearningMode.ALWAYS,
            schema=DeveloperProfile,
        ),
    ),
)


if __name__ == "__main__":
    user_id = "alex@example.com"

    # Share info that maps to schema fields

    agent.print_response(
        "Hi! I'm Alex Chen, a senior backend engineer at Stripe. "
        "I've been coding for about 12 years now.",
        user_id=user_id,
        session_id="conv_1",
        stream=True,
    )
    agent.learning_machine.user_profile_store.print(user_id=user_id)

    # Add tech stack details

    agent.print_response(
        "I mainly work with Go and Python. For Python, I use FastAPI "
        "and SQLAlchemy a lot. I'm also familiar with Rust.",
        user_id=user_id,
        session_id="conv_2",
        stream=True,
    )
    agent.learning_machine.user_profile_store.print(user_id=user_id)

    agent.print_response(
        "How should I structure a new microservice?",
        user_id=user_id,
        session_id="conv_3",
        stream=True,
    )
