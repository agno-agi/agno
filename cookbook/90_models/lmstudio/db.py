"""Use LM Studio and PostgreSQL to answer a follow-up question with chat history.

Start PostgreSQL with ./cookbook/scripts/run_pgvector.sh. The agent can
search the web and saves both turns in the local database.
"""

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.models.lmstudio import LMStudio
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model=LMStudio(id="qwen2.5-7b-instruct-1m"),
        db=PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai"),
        tools=[WebSearchTools()],
        add_history_to_context=True,
    )

    agent.print_response("How many people live in Canada?", stream=True)
    agent.print_response("What is its national anthem called?", stream=True)
