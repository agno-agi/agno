"""Answer questions from the local index."""

from agno.agent import Agent
from knowledge import db, knowledge

knowledge_agent = Agent(
    db=db,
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
    knowledge_agent.print_response(
        "What does this product do? How do I get started?",
        stream=True,
    )
