"""Let an agent search the index built in index_pages.py."""

from os import environ

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge

if __name__ == "__main__":
    db = PostgresDb(db_url=environ["DB_URL"])
    docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])
    agent = Agent(
        name="Docs Agent",
        model="openai:gpt-6.1-terra",
        knowledge=docs,
        search_knowledge=True,
    )

    agent.print_response("How do I build an agent? Cite the page URL.", stream=True)
