"""Share compact search between a tool and each turn's initial context."""

from os import environ

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge, SearchResultFormat
from agno.models.openai import OpenAIResponses

# ---------------------------------------------------------------------------
# Use the index from 01_index.py
# ---------------------------------------------------------------------------

db = PostgresDb(db_url=environ["DB_URL"])
docs = DocsKnowledge(
    db=db,
    url=environ["DOCS_URL"],
    search_result_format=SearchResultFormat(
        score_precision=3,
        unavailable_message="Documentation search is unavailable.",
    ),
)
search = docs.search_tool(name="search_docs")
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    add_history_to_context=True,
    instructions="Answer from the supplied documentation. Cite page URLs and search for missing details.",
    context=docs.context(include_previous_query=True, expansion_timeout=2),
    tools=[search],
)

# ---------------------------------------------------------------------------
# Run a standalone search, then start a conversation
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    result = search.invoke(query="Session storage", alternatives=["session_id"])
    print(result.content)
    agent.print_response("How do I give an agent memory?")
    agent.print_response("How do I clear it?")
