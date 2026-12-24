"""Index a soup recipe and stream the agent's answer with async Elasticsearch."""

import asyncio
from contextlib import AsyncExitStack
from uuid import uuid4


async def main() -> None:
    from agno.agent import Agent
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.elasticsearch import Elasticsearch

    vector_db = Elasticsearch(
        index_name=f"soup-{uuid4().hex}", url="http://127.0.0.1:9200"
    )
    async with AsyncExitStack() as cleanup:
        # Drop this run's index before closing both Elasticsearch clients.
        cleanup.push_async_callback(vector_db.async_close)
        if await vector_db.async_exists():
            raise RuntimeError("This index already exists. Run again for a fresh name.")
        print(f"Temporary index: {vector_db.index_name}")
        # Knowledge checks and creates the index synchronously.
        knowledge = await asyncio.to_thread(Knowledge, vector_db=vector_db)
        cleanup.push_async_callback(vector_db.async_drop)

        await knowledge.ainsert(
            name="Tom kha gai",
            text_content=(
                "Simmer galangal and lemongrass in coconut milk with cooked chicken. "
                "Take the soup off the heat before adding lime juice."
            ),
        )
        if not await vector_db.async_name_exists("Tom kha gai"):
            raise RuntimeError("The soup recipe is missing. Check the ingestion log.")

        agent = Agent(model="openai:gpt-6.1-terra", knowledge=knowledge)
        await agent.aprint_response(
            "Search the recipe for tom kha gai. When should I add lime juice?",
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
