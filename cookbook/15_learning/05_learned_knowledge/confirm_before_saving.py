"""Ask the model to propose a lesson and choose whether to save it."""

from os import getenv
from uuid import uuid4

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

    learning = LearningMachine(
        knowledge=knowledge,
        learned_knowledge=LearnedKnowledgeConfig(
            mode=LearningMode.PROPOSE, namespace="global"
        ),
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
        instructions="""\
Propose a reusable lesson before saving it.
Wait for approval in a separate message before using save_learning.
""",
    )

    user_id = "propose@example.com"
    session_id = str(uuid4())
    proposal = agent.run(
        "We caught missing columns by testing our importer with a tiny CSV first. What lesson would you save?",
        user_id=user_id,
        session_id=session_id,
    )
    proposal.raise_for_status()
    print(proposal.content)
    print(
        "Tools before confirmation", [tool.tool_name for tool in proposal.tools or []]
    )

    # PROPOSE is a prompt, so the model has access to save_learning even before this reply.
    approved = input("Ask the agent to save this lesson? [y/N] ").strip().lower() in {
        "y",
        "yes",
    }
    reply = agent.run(
        "Yes, save that lesson." if approved else "No, do not save that lesson.",
        user_id=user_id,
        session_id=session_id,
    )
    reply.raise_for_status()
    print(reply.content)
    print("Tools after confirmation", [tool.tool_name for tool in reply.tools or []])
    lessons = learning.recall(message="CSV importer").get("learned_knowledge")
    print("Matching lessons", [lesson.learning for lesson in lessons or []])
