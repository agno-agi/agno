"""Use saved research interests to personalize a second web search."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import (
    LearningMachine,
    LearningMode,
    UserMemoryConfig,
    UserProfileConfig,
)
from agno.tools.websearch import WebSearchTools

db = SqliteDb(db_file="tmp/learning/07_research_assistant.db")


def create_research_assistant(user_id: str, session_id: str) -> Agent:
    return Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
You are a research assistant.
Search the web when asked about current topics.
Keep responses focused and cite sources.
""",
        tools=[WebSearchTools()],
        learning=LearningMachine(
            user_profile=UserProfileConfig(
                mode=LearningMode.ALWAYS,
            ),
            user_memory=UserMemoryConfig(
                mode=LearningMode.ALWAYS,
            ),
        ),
        user_id=user_id,
        session_id=session_id,
        add_history_to_context=True,
    )


if __name__ == "__main__":
    user_id = "researcher@example.com"

    agent = create_research_assistant(user_id, "research_session_1")
    agent.print_response(
        "Hi, I'm Dr. Sarah Kim. I'm a neuroscience researcher at MIT. "
        "Can you search for recent papers on brain-computer interfaces?",
        stream=True,
    )

    lm = agent.learning_machine
    print("Profile")
    lm.user_profile_store.print(user_id=user_id)
    print("Memories")
    lm.user_memory_store.print(user_id=user_id)

    agent = create_research_assistant(user_id, "research_session_2")
    lm = agent.learning_machine
    agent.print_response(
        "What do you know about me? Also, search for the latest on neural implants.",
        stream=True,
    )

    print("Profile")
    lm.user_profile_store.print(user_id=user_id)
    print("Memories")
    lm.user_memory_store.print(user_id=user_id)
