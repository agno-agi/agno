"""Check a workshop booking against a short note in memory."""

from agno.agent import Agent
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.tools.knowledge import KnowledgeTools
from agno.vectordb.qdrant import Qdrant

if __name__ == "__main__":
    notes = Knowledge(
        vector_db=Qdrant(
            collection="workshop",
            location=":memory:",
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        )
    )
    notes.insert(
        name="Workshop booking",
        text_content="The Cedar room holds 18 people. The Oak room holds 30. "
        "Both have a projector, but only Cedar has a whiteboard.",
    )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[KnowledgeTools(knowledge=notes)],
        instructions="""\
Search the booking notes and check every requirement.
Explain which constraints you can meet and what needs to change.
""",
    )
    question = "Which room can host 24 people with a projector and a whiteboard?"
    agent.print_response(question, stream=True)
