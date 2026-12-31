"""Answer questions from the local index."""

from agno.agent import Agent
from agno.knowledge import Knowledge
from knowledge import build_knowledge


def build_agent(knowledge: Knowledge) -> Agent:
    return Agent(
        db=knowledge.db,
        name="Knowledge Agent",
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        instructions="""\
        Help users understand and use our product.

        Search your knowledge base before answering.
        Use examples from the documentation whenever possible.
        Cite the pages you used to answer the question.
        If you can't find the answer, say so.
        """,
    )


if __name__ == "__main__":
    knowledge_agent = build_agent(build_knowledge())
    knowledge_agent.print_response(
        "What does this product do? How do I get started?",
        stream=True,
    )
