"""Give a Spanish tutor user-specific memory and a shared teaching notebook."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.google import GeminiEmbedder
from agno.learn import (
    LearnedKnowledgeConfig,
    LearningMachine,
    LearningMode,
    UserMemoryConfig,
)
from agno.models.google import Gemini
from agno.tools.reasoning import ReasoningTools
from agno.vectordb.chroma import ChromaDb, SearchType


def build_tutor(db: SqliteDb) -> Agent:
    notebook = Knowledge(
        name="Teaching methods",
        contents_db=db,
        vector_db=ChromaDb(
            collection="teaching-methods",
            search_type=SearchType.hybrid,
            embedder=GeminiEmbedder(),
        ),
    )
    return Agent(
        name="Personal Tutor",
        model=Gemini(id="gemini-3.7-flash"),
        instructions="""\
Practice Spanish through short role plays.
Remember individual preferences in user memory.
Save only reusable teaching techniques in the shared notebook.
""",
        tools=[ReasoningTools()],
        learning=LearningMachine(
            db=db,
            model=Gemini(id="gemini-3.7-flash"),
            user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
            knowledge=notebook,
            learned_knowledge=LearnedKnowledgeConfig(mode=LearningMode.AGENTIC),
        ),
        db=db,
        add_history_to_context=True,
        num_history_runs=3,
    )


if __name__ == "__main__":
    from _db import lesson_db

    with lesson_db() as db:
        tutor = build_tutor(db)
        tutor.print_response(
            "Remember that my Spanish is intermediate and I prefer hints in English. "
            "Practice ordering lunch. Save the general teaching tip of offering a hint before a correction.",
            user_id="student",
            session_id="lunch",
            stream=True,
        )
        print("New session")
        tutor.print_response(
            "Use my preferences to help me ask for directions. What did you remember?",
            user_id="student",
            session_id="directions",
            stream=True,
        )
