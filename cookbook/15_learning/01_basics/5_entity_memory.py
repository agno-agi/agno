"""Track a company and its CTO, then recall them in a fresh session."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import EntityMemoryConfig, LearningMachine

db = SqliteDb(db_file="tmp/learning/01_5_entity_memory.db")

NAMESPACE = f"basics_{uuid4().hex[:6]}"

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    instructions="You are a sales assistant. Acknowledge notes briefly.",
    learning=LearningMachine(
        entity_memory=EntityMemoryConfig(namespace=NAMESPACE),
    ),
)


if __name__ == "__main__":
    agent.print_response(
        "Note on Acme Corp: fintech startup in SF, about 50 people. "
        "Jane Smith is their CTO.",
        session_id="s1",
        stream=True,
    )

    # A fresh session: the entity directory plus relevance recall carry the
    # context - no tool call needed to answer.
    agent.print_response(
        "What do we know about Acme?",
        session_id="s2",
        stream=True,
    )
