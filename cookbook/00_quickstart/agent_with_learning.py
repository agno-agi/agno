"""Teach a research rule to one agent and reuse it with another user."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.learn import LearnedKnowledgeConfig, LearningMachine, LearningMode
from agno.vectordb.chroma import ChromaDb
from agno.vectordb.search import SearchType


def build_learning_agent() -> Agent:
    lessons = Knowledge(
        name="Research methods",
        vector_db=ChromaDb(
            collection="research_methods",
            path="tmp/quickstart/openai/learning",
            persistent_client=True,
            search_type=SearchType.hybrid,
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )
    return Agent(
        name="Agent with Learning",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(
            id="quickstart-learning-db", db_file="tmp/quickstart/openai/learning.db"
        ),
        learning=LearningMachine(
            knowledge=lessons,
            learned_knowledge=LearnedKnowledgeConfig(mode=LearningMode.AGENTIC),
        ),
        instructions="""Search for related lessons before saving a rule or answering a question.
Save a requested rule only if it is new and useful to other researchers.
Keep private information and changing stock prices out of the shared store.""",
    )


if __name__ == "__main__":
    agent = build_learning_agent()
    lesson = agent.run(
        "Remember this rule for semiconductor research. Separate short-term inventory changes from long-term demand.",
        user_id="analyst",
        session_id=str(uuid4()),
    )
    lesson.raise_for_status()
    print("Analyst", lesson.content)

    answer = agent.run(
        "What rule should I use when comparing two semiconductor companies?",
        user_id="editor",
        session_id=str(uuid4()),
    )
    answer.raise_for_status()
    for call in answer.tools or []:
        print("Tool used", call.tool_name)
    print("Editor", answer.content)
