"""Use Claude for both the conversation and automatic profile extraction."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine
from agno.models.anthropic import Claude

agent = Agent(
    model=Claude(id="claude-sonnet-4-6"),
    db=SqliteDb(db_file="tmp/learning/claude_profile.db"),
    learning=LearningMachine(user_profile=True),
)

if __name__ == "__main__":
    user_id = "emily@example.com"
    agent.print_response(
        "I'm Emily Carter. Please call me Em.",
        user_id=user_id,
        session_id="introduction",
        stream=True,
    )
    agent.learning_machine.user_profile_store.print(user_id=user_id)
    agent.print_response(
        "What name do I prefer?",
        user_id=user_id,
        session_id="follow-up",
        stream=True,
    )
