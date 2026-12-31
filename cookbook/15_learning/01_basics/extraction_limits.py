"""Compare a global limit of five extraction calls with a three-call memory limit."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import (
    LearningMachine,
    LearningMode,
    UserMemoryConfig,
    UserProfileConfig,
)

db = SqliteDb(db_file="tmp/learning/01_6_extraction_limits.db")

# Global max_updates_per_run=5 applies to all stores unless overridden.
# user_profile: inherits 5 from LearningMachine
# user_memory: explicit override to 3
agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    learning=LearningMachine(
        max_updates_per_run=5,
        user_profile=UserProfileConfig(mode=LearningMode.ALWAYS),
        user_memory=UserMemoryConfig(mode=LearningMode.ALWAYS, max_updates_per_run=3),
    ),
)


if __name__ == "__main__":
    user_id = "demo@example.com"
    session_id = "extraction-limits-demo"

    print("User profile limit: 5 (global)")
    print("User memory limit: 3 (override)")

    agent.print_response(
        "Hi, I'm Sarah Chen, VP of Engineering at TechCorp. "
        "I prefer detailed technical explanations with code examples. "
        "I work remotely from Seattle and focus on distributed systems. "
        "Quick context on our team: "
        "Marcus Lee is our CTO, he reports to CEO Jane Smith. "
        "Alice Wang leads Backend, Bob Martinez leads DevOps. "
        "We use PostgreSQL, Redis, and Kubernetes. "
        "Last week we migrated to AWS us-west-2. "
        "Our Series B closed at $50M last month.",
        user_id=user_id,
        session_id=session_id,
        stream=True,
    )

    lm = agent.learning_machine

    print("User Profile (limit: 5)")
    lm.user_profile_store.print(user_id=user_id)

    print("User Memory (limit: 3)")
    lm.user_memory_store.print(user_id=user_id)
