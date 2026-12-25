"""Let two reviewers share a reusable lesson across separate sessions."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.knowledge import Knowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.learn import LearnedKnowledgeConfig, LearningMachine, LearningMode
from agno.vectordb.chroma import ChromaDb


def reviewer(name: str, lessons: Knowledge) -> Agent:
    return Agent(
        name=name,
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        learning=LearningMachine(
            knowledge=lessons,
            learned_knowledge=LearnedKnowledgeConfig(
                mode=LearningMode.AGENTIC, namespace="global"
            ),
        ),
        instructions="""\
Search shared lessons before answering. Save only reusable review methods when asked.
Keep supplier names, private data and case-specific findings out of shared lessons.
""",
    )


if __name__ == "__main__":
    lessons = Knowledge(
        vector_db=ChromaDb(
            collection="review_methods",
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        )
    )
    risk = reviewer("Risk officer", lessons)
    analyst = reviewer("Analyst", lessons)
    saved = risk.run(
        "Save this lesson: compare peak-season delivery with the same months last year.",
        session_id="retrospective",
    )
    saved.raise_for_status()
    if not any(
        t.tool_name == "save_learning"
        and not t.tool_call_error
        and str(t.result).startswith("Learning saved:")
        for t in saved.tools or []
    ):
        raise RuntimeError("The risk officer did not save a lesson.")
    print("Risk officer", saved.content)
    found = analyst.run(
        "Search shared lessons. How should I compare seasonal delivery performance?",
        session_id="next-review",
    )
    found.raise_for_status()
    if not any(
        t.tool_name == "search_learnings" and not t.tool_call_error
        for t in found.tools or []
    ):
        raise RuntimeError("The analyst did not search shared lessons.")
    print("Analyst", found.content)
    print(
        "Tools requested",
        [t.tool_name for t in (saved.tools or []) + (found.tools or [])],
    )
