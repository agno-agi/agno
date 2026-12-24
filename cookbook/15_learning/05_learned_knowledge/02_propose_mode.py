"""Ask for confirmation before saving a lesson. The model decides whether to follow the request."""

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

    knowledge = Knowledge(
        vector_db=PgVector(
            db_url=db_url,
            table_name="propose_learnings",
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
When you discover a valuable insight, propose saving it.
Wait for user confirmation before using save_learning.
""",
        learning=LearningMachine(
            knowledge=knowledge,
            learned_knowledge=LearnedKnowledgeConfig(
                mode=LearningMode.PROPOSE,
            ),
        ),
    )

    user_id = "propose@example.com"
    session_id = "propose_session"

    # User shares experience
    print("MESSAGE 1: User shares experience")

    agent.print_response(
        "I just spent 2 hours debugging why my Docker container couldn't "
        "connect to localhost. Turns out you need to use host.docker.internal "
        "on Mac to access the host machine from inside a container.",
        user_id=user_id,
        session_id=session_id,
        stream=True,
    )
    # Agent should propose saving this

    # User confirms
    print("MESSAGE 2: User confirms")

    agent.print_response(
        "Yes, please save that. It would be helpful.",
        user_id=user_id,
        session_id=session_id,
        stream=True,
    )
    agent.learning_machine.learned_knowledge_store.print(query="docker localhost")

    # Rejection example
    print("MESSAGE 3: User shares, then rejects")

    agent.print_response(
        "I fixed my bug by restarting my computer.",
        user_id=user_id,
        session_id="session_2",
        stream=True,
    )

    agent.print_response(
        "No, don't save that. It's not generally useful.",
        user_id=user_id,
        session_id="session_2",
        stream=True,
    )
    agent.learning_machine.learned_knowledge_store.print(query="restart")
