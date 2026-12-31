"""
Knowledge Management Tools
==========================

An operator agent that manages a knowledge base by chat: ingest a
selection of website pages, inspect coverage and refresh content.

This is the write side of knowledge. Hand it to a builder or operator
agent; end-user-facing agents get search only (search_knowledge=True).
remove_content requires confirmation by default. search_knowledge_content and
read_knowledge_page leave the agent's built-in knowledge tools available.

When upgrading an existing sitemap import, refresh it with the original
knowledge.insert(url=..., reader=SitemapReader(...)) settings. To switch to
page ingestion, use a new collection and verify coverage before retiring the
old site. The management tools leave the original rows and vectors intact.

Requirements:
- lancedb for local storage and safe replacement of changed pages
- OPENAI_API_KEY

"""

import asyncio

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.models.openai import OpenAIResponses
from agno.tools.knowledge import KnowledgeManagementTools
from agno.vectordb.lancedb import LanceDb

# ---------------------------------------------------------------------------
# Create Knowledge
# ---------------------------------------------------------------------------
knowledge = Knowledge(
    db=SqliteDb(db_file="tmp/knowledge_contents.db"),
    name="Product Docs",
    allowed_hosts=["docs.agno.com"],
    vector_db=LanceDb(
        table_name="product_docs",
        uri="tmp/knowledge_vectors",
        embedder=OpenAIEmbedder(id="text-embedding-3-small"),
    ),
)

# ---------------------------------------------------------------------------
# Create the operator agent
# ---------------------------------------------------------------------------
operator = Agent(
    name="Knowledge Operator",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[KnowledgeManagementTools(knowledge=knowledge, max_pages=5)],
    markdown=True,
)


# ---------------------------------------------------------------------------
# Run Demo
# ---------------------------------------------------------------------------
async def main() -> None:
    await operator.aprint_response(
        "Load https://docs.agno.com into the knowledge base."
    )
    await operator.aprint_response("What do we have loaded now?")


if __name__ == "__main__":
    asyncio.run(main())
