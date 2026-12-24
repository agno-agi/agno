"""Build an operations assistant with six learning stores, including shared PgVector knowledge."""

from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.learn import LearningMachine
from agno.models.openai import OpenAIResponses
from agno.vectordb.pgvector import PgVector, SearchType


def create_ops_assistant() -> Agent:
    db_url = getenv("LEARNING_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
    db = PostgresDb(id="learning-demo-db", db_url=db_url)

    # Learned Knowledge needs a vector store for semantic search.
    knowledge = Knowledge(
        vector_db=PgVector(
            db_url=db_url,
            table_name="learning_demo_knowledge",
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )

    learning = LearningMachine(
        db=db,
        model=OpenAIResponses(id="gpt-6.1-terra"),
        knowledge=knowledge,
        user_profile=True,
        user_memory=True,
        session_context=True,
        entity_memory=True,
        learned_knowledge=True,
        decision_log=True,
    )

    return Agent(
        id="ops-assistant",
        name="Ops Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
        instructions="""\
You are an engineering operations assistant.
Keep answers short and practical.
Search your learnings before answering substantive questions.
When the user shares a team-wide insight or asks you to remember one, save it with the save_learning tool.
Record significant recommendations with log_decision. Include the reasons and alternatives.
""",
    )


if __name__ == "__main__":
    assistant = create_ops_assistant()
    print(assistant.name)
    print("Configured stores", list(assistant.learning_machine.stores))
