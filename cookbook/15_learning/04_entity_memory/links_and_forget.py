"""Link people to projects and inspect an archived project in a fresh namespace."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import EntityMemoryConfig, LearningMachine

db = SqliteDb(db_file="tmp/learning/04_02_links_and_forget.db")


NAMESPACE = f"links_{uuid4().hex[:6]}"

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    instructions="You are a team tracker. Record what you are told, briefly.",
    learning=LearningMachine(
        entity_memory=EntityMemoryConfig(namespace=NAMESPACE),
    ),
)


if __name__ == "__main__":
    store = agent.learning_machine.entity_memory_store

    agent.print_response(
        "Sarah Chen designs the radar project. Tom Alvarez runs the infra platform. "
        "Radar depends on the infra platform.",
        session_id="s1",
        stream=True,
    )

    print("Check the relationship from both directions")
    store.print(entity_id="radar", entity_type="project", namespace=NAMESPACE)
    store.print(entity_id="sarah_chen", entity_type="person", namespace=NAMESPACE)

    agent.print_response(
        "Who and what are you tracking right now? List everything.",
        session_id="s2",
        stream=True,
    )

    agent.print_response(
        "We cancelled the radar project. Archive it.",
        session_id="s3",
        stream=True,
    )

    print("Search results including archived projects")
    print(store.search_entities(query="radar", namespace=NAMESPACE))
