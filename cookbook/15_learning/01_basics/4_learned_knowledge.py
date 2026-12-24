"""Save an engineering lesson that another user can retrieve with PgVector."""

from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.learn import LearnedKnowledgeConfig, LearningMachine, LearningMode
from agno.vectordb.pgvector import PgVector, SearchType

if __name__ == "__main__":
    db_url = getenv("LEARNING_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
    db = PostgresDb(db_url=db_url)

    # Learned knowledge requires a vector DB for semantic search.
    knowledge = Knowledge(
        vector_db=PgVector(
            db_url=db_url,
            table_name="learned_knowledge_demo",
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="Be concise. Search for relevant learnings before answering questions.",
        learning=LearningMachine(
            knowledge=knowledge,
            learned_knowledge=LearnedKnowledgeConfig(
                mode=LearningMode.AGENTIC,
            ),
        ),
    )

    user_id = "learner@example.com"

    agent.print_response(
        "Save this: Always check cloud egress costs first - they vary 10x between providers.",
        user_id=user_id,
        session_id="session_1",
        stream=True,
    )
    agent.learning_machine.learned_knowledge_store.print(query="cloud")

    agent.print_response(
        "I'm picking a cloud provider for a 10TB daily data pipeline. Key considerations?",
        user_id="different_user@example.com",
        session_id="session_2",
        stream=True,
    )
