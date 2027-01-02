"""
Multiple Knowledge Instances in AgentOS
============================================================

This cookbook demonstrates how to configure multiple Knowledge instances
in AgentOS, each with isolated content.

AgentOS generates each collection ID from its name. The second company
catalog sets an explicit ID because it shares the first catalog's name.
The two company catalogs also use separate vector tables. The collections
that share a vector table filter search results by name.

This example uses live Python objects. The registry warns about the repeated
name because saved components look up knowledge by name. Give each catalog a
unique name if you plan to load saved components.

GET /config lists the collections. Use knowledge_id to select one at
GET /knowledge/config.
"""

from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge.knowledge import Knowledge
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.vectordb.pgvector import PgVector

# Database connections
db_url = getenv("DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
contents_db = PostgresDb(
    db_url=db_url,
    knowledge_table="knowledge_contents",
)
vector_db = PgVector(
    table_name="knowledge_vectors",
    db_url=db_url,
)

# Create Knowledge instances
company_knowledge = Knowledge(
    name="Company Knowledge Base",
    description="Unified knowledge from multiple sources",
    contents_db=contents_db,
    vector_db=vector_db,
    isolate_vector_search=True,
    # content_sources=[sharepoint, github_docs, azure_blob],
)

personal_knowledge = Knowledge(
    name="Personal Knowledge Base",
    description="Unified knowledge from multiple sources",
    contents_db=contents_db,
    vector_db=vector_db,
    isolate_vector_search=True,
    # content_sources=[sharepoint, github_docs, azure_blob],
)

company_knowledge_db = PostgresDb(
    db_url=db_url,
    knowledge_table="knowledge_contents2",
)

company_knowledge_additional = Knowledge(
    id="company-archive",
    name="Company Knowledge Base",
    description="Unified knowledge from multiple sources",
    contents_db=company_knowledge_db,
    vector_db=PgVector(table_name="archive_vectors", db_url=db_url),
    # content_sources=[sharepoint, github_docs, azure_blob],
)

agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    knowledge=company_knowledge,
    search_knowledge=True,
)

agent_os = AgentOS(
    knowledge=[company_knowledge, company_knowledge_additional, personal_knowledge],
    agents=[agent],
)
app = agent_os.get_app()

# ============================================================================
# Run AgentOS
# ============================================================================
if __name__ == "__main__":
    # Serves a FastAPI app exposed by AgentOS. Use reload=True for local dev.
    agent_os.serve(app="multiple_knowledge_instances:app", reload=True)
