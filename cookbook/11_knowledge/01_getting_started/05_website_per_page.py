"""Index up to 25 documentation pages and ask the agent to cite its source."""

import asyncio


async def main() -> None:
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.knowledge.knowledge import Knowledge
    from agno.knowledge.reader.sitemap_reader import SitemapReader
    from agno.vectordb.qdrant import Qdrant

    # Keep both stores across runs so the reader can refresh changed pages.
    knowledge = Knowledge(
        name="Agno Docs",
        content_db=SqliteDb(db_file="tmp/agno_docs_contents.db"),
        vector_db=Qdrant(collection="website-pages", url="http://localhost:6333"),
    )
    await knowledge.ainsert(
        url="https://docs.agno.com",
        reader=SitemapReader(max_pages=25),
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        instructions="""\
Search the documentation for the answer.
Cite the URL of the page you used. If no page answers the question, say so.""",
    )
    await agent.aprint_response("What is an Agent in Agno?", stream=True)


if __name__ == "__main__":
    asyncio.run(main())
