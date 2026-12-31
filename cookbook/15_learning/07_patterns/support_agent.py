"""Share a troubleshooting tip between two sample tickets using PgVector."""

from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.learn import (
    EntityMemoryConfig,
    LearnedKnowledgeConfig,
    LearningMachine,
    LearningMode,
    SessionContextConfig,
    UserProfileConfig,
)
from agno.vectordb.pgvector import PgVector, SearchType

db_url = getenv("LEARNING_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
db = PostgresDb(db_url=db_url)


# Shared knowledge base for solutions
def create_support_agent(
    customer_id: str, ticket_id: str, org_id: str, knowledge: Knowledge
) -> Agent:
    """Create a support agent for a specific ticket."""
    return Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        add_history_to_context=True,
        instructions="""\
You are a helpful support agent.
Check if similar issues have been solved before.
Save successful solutions for future reference.
""",
        learning=LearningMachine(
            knowledge=knowledge,
            user_profile=UserProfileConfig(
                mode=LearningMode.ALWAYS,
            ),
            session_context=SessionContextConfig(
                enable_planning=True,
            ),
            entity_memory=EntityMemoryConfig(  # AGENTIC-only: the agent records through its four tools
                namespace=f"org:{org_id}:support",
            ),
            learned_knowledge=LearnedKnowledgeConfig(
                mode=LearningMode.AGENTIC,
            ),
        ),
        user_id=customer_id,
        session_id=ticket_id,
    )


if __name__ == "__main__":
    knowledge = Knowledge(
        vector_db=PgVector(
            db_url=db_url,
            table_name="support_kb",
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )

    org_id = "acme"

    agent = create_support_agent(
        "customer_1@example.com", "ticket_001", org_id, knowledge
    )
    agent.print_response(
        "I can't log into my account. It says 'invalid credentials' "
        "even though I know my password is correct. I'm using Chrome.",
        stream=True,
    )

    agent.print_response(
        "Clearing the cache worked! Thanks so much!",
        stream=True,
    )
    agent.learning_machine.learned_knowledge_store.print(query="login chrome cache")

    agent2 = create_support_agent(
        "customer_2@example.com", "ticket_002", org_id, knowledge
    )
    agent2.print_response(
        "Login not working in Chrome, says wrong password but I'm sure it's right.",
        stream=True,
    )
