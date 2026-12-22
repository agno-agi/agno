"""
Prefetch Knowledge
==================

Search a small in-memory knowledge base before the first model call.
Requires chromadb and an OpenAI API key. Try asking about export retention.
"""

import asyncio

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunInput
from agno.vectordb.chroma import ChromaDb

# ---------------------------------------------------------------------------
# Search the knowledge base
# ---------------------------------------------------------------------------
knowledge = Knowledge(vector_db=ChromaDb(collection="support-articles"))


async def prefetch_docs(run_input: RunInput) -> str:
    docs = await knowledge.asearch(
        query=run_input.input_content_string(), max_results=1
    )
    return "\n".join(doc.content for doc in docs)


# ---------------------------------------------------------------------------
# Create the Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna", store=False),
    instructions="Answer using the supplied documentation. Say when it doesn't cover the question.",
    context=prefetch_docs,
)


# ---------------------------------------------------------------------------
# Run the Agent
# ---------------------------------------------------------------------------
async def main() -> None:
    await knowledge.ainsert(
        name="Exports",
        text_content="Download links for data exports expire after 36 hours.",
    )
    await knowledge.ainsert(
        name="Invitations", text_content="Workspace invitations expire after 7 days."
    )
    await agent.aprint_response("How long do I have to download an export?")


if __name__ == "__main__":
    asyncio.run(main())
