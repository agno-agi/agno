"""Share compact search between a tool and each turn's initial context."""

from os import environ

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge
from agno.knowledge.page import CompactPageSearch, PageEvidence
from agno.models.openai import OpenAIResponses

# ---------------------------------------------------------------------------
# Use the index from 01_index.py
# ---------------------------------------------------------------------------

db = PostgresDb(db_url=environ["DB_URL"])
docs = DocsKnowledge(db=db, url=environ["DOCS_URL"])
search = CompactPageSearch(score_precision=3, max_output_bytes=24_000)


def render(evidence: PageEvidence) -> str:
    if evidence.error:
        return "Documentation search is unavailable."
    # Changed or unavailable pages already contain their original excerpts.
    return evidence.render()


context = docs.context(
    page_output=search,
    include_previous_query=True,
    expand_pages=True,
    max_page_chars=24_000,
    expansion_timeout=2,
    renderer=render,
)
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    add_history_to_context=True,
    instructions="Answer from the supplied documentation. Cite page URLs and search for missing details.",
    context=context,
    tools=docs.get_tools(page_results=True, page_output=search),
)

# ---------------------------------------------------------------------------
# Run a standalone search, then start a conversation
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    result = search.run(docs, "Session storage", alternatives=["session_id"])
    print(search.dumps(result))
    agent.print_response("How do I give an agent memory?")
    agent.print_response("How do I clear it?")
