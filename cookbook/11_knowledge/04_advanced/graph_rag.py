"""Query relationships in a LightRAG graph built from the bundled coffee guide.

Upload the guide once with ../05_integrations/rag/agentic_rag_with_lightrag.py --upload
and wait for indexing to finish before running this script.
"""

import asyncio
from os import getenv

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.lightrag import LightRag


async def main() -> None:
    knowledge = Knowledge(
        vector_db=LightRag(
            server_url="http://localhost:9621", api_key=getenv("LIGHTRAG_API_KEY")
        )
    )
    question = "How are espresso, cappuccino and latte related?"
    matches = await knowledge.asearch(question)
    if not matches:
        raise RuntimeError(
            "No graph results. Check the LightRAG server and coffee guide indexing."
        )
    for match in matches:
        print(match.content[:250])

    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        instructions="""\
Use the coffee guide to identify the common ingredient.
Explain how the drinks differ in preparation and serving size.""",
    )
    await agent.aprint_response(question, stream=True)


if __name__ == "__main__":
    asyncio.run(main())
