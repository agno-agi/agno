"""Track a company and its CTO, then recall them in a fresh session."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import EntityMemoryConfig, LearningMachine, LearningMode

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/01_5_entity_memory.db")
    user_id = "sales@example.com"
    namespace = f"basics_{uuid4().hex}"
    learning = LearningMachine(
        entity_memory=EntityMemoryConfig(mode=LearningMode.AGENTIC, namespace=namespace)
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
        instructions="""\
Track fictional customers and their contacts. Record the supplied facts before replying.
""",
    )

    for session_id, message in (
        (
            "s1",
            "Remember Acme Corp, a fictional company in San Francisco. Jane Smith is its CTO.",
        ),
        ("s2", "What do we know about Acme Corp?"),
    ):
        print(message)
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        print("Tools used", [tool.tool_name for tool in result.tools or []])
        memory = learning.recall(
            user_id=user_id, namespace=namespace, message="Acme Corp"
        ).get("entity_memory")
        for entity in (memory or {}).get("entities", []):
            print(entity.get_context_text())
