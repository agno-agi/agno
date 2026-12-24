"""Fetch one support article before the first model call."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunInput


async def main() -> None:
    from agno.vectordb.chroma import ChromaDb

    knowledge = Knowledge(
        vector_db=ChromaDb(collection=f"support-{uuid4().hex}"),
    )
    await knowledge.ainsert(
        name="Exports",
        text_content="Download links for data exports expire after 36 hours.",
    )
    await knowledge.ainsert(
        name="Invitations",
        text_content="Workspace invitations expire after 7 days.",
    )

    async def prefetch_docs(run_input: RunInput) -> str:
        docs = await knowledge.asearch(
            query=run_input.input_content_string(),
            max_results=1,
        )
        return "\n".join(doc.content for doc in docs)

    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        context=prefetch_docs,
        instructions="""\
Answer using the supplied documentation.
Say when the article does not cover the question.
""",
    )
    await agent.aprint_response(
        "How long do I have to download an export?", stream=True
    )


if __name__ == "__main__":
    asyncio.run(main())
