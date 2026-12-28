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

    learning = LearningMachine(
        knowledge=knowledge,
        learned_knowledge=LearnedKnowledgeConfig(
            mode=LearningMode.AGENTIC, namespace="global"
        ),
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
        instructions="""\
Search for relevant lessons before answering.
Save only reusable engineering practices when asked.
""",
    )

    saved = agent.run(
        "Remember to compare outbound transfer costs before choosing a cloud provider.",
        user_id="learner@example.com",
        session_id="session_1",
    )
    saved.raise_for_status()
    print(saved.content)
    lessons = learning.recall(message="cloud transfer costs").get("learned_knowledge")
    print("Matching lessons", [lesson.learning for lesson in lessons or []])

    answer = agent.run(
        "Which costs should I check for a daily data export?",
        user_id="different_user@example.com",
        session_id="session_2",
    )
    answer.raise_for_status()
    print(answer.content)
