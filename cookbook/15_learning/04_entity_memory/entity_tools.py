"""Follow the Radar project from its first blocker to release."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import EntityMemoryConfig, LearningMachine

db = SqliteDb(db_file="tmp/learning/04_01_the_four_tools.db")


NAMESPACE = f"four_tools_{uuid4().hex[:6]}"

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    instructions="You are a project tracker. Record what you are told, briefly.",
    learning=LearningMachine(
        entity_memory=EntityMemoryConfig(namespace=NAMESPACE),
    ),
)


if __name__ == "__main__":
    store = agent.learning_machine.entity_memory_store

    agent.print_response(
        "Track the radar project: it is blocked on security review, and Sarah Chen is the designer.",
        session_id="s1",
        stream=True,
    )

    agent.print_response(
        "Good news: radar shipped v1 to production today.",
        session_id="s2",
        stream=True,
    )

    print("Current facts about Radar")
    store.print(entity_id="radar", entity_type="project", namespace=NAMESPACE)

    agent.print_response(
        "What do you know about radar?",
        session_id="s3",
        stream=True,
    )
