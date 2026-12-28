"""Teach one user’s lesson to another using local Chroma storage and OpenAI embeddings."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.learn import LearnedKnowledgeConfig, LearningMachine, LearningMode
from agno.vectordb.chroma import ChromaDb, SearchType

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/00_03_learned_knowledge.db")

    knowledge = Knowledge(
        name="Agent Learnings",
        vector_db=ChromaDb(
            name="learnings",
            path="tmp/learning/chromadb",
            persistent_client=True,
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Save only reusable engineering lessons. Leave personal information out.
Search saved lessons before recommending a cloud provider.
""",
        learning=LearningMachine(
            knowledge=knowledge,
            learned_knowledge=LearnedKnowledgeConfig(mode=LearningMode.AGENTIC),
        ),
    )

    print("First engineer: save a lesson")
    agent.print_response(
        "Save this lesson: before choosing a cloud provider, estimate the "
        "cost of moving data out of its network.",
        user_id="engineer_1@example.com",
        session_id="session_1",
        stream=True,
    )
    lm = agent.learning_machine
    lm.learned_knowledge_store.print(query="cloud")

    print("Second engineer: apply the lesson")
    agent.print_response(
        "I'm picking a cloud provider for a data pipeline. Give me 2 key considerations.",
        user_id="engineer_2@example.com",
        session_id="session_2",
        stream=True,
    )
