"""Share compact search between a tool and each turn's initial context."""

from os import environ
from uuid import uuid4

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import DocsKnowledge, SearchResultFormat


if __name__ == "__main__":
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
        model="openai:gpt-6.1-terra",
        db=db,
        session_id=str(uuid4()),
        add_history_to_context=True,
        instructions="""Answer from the supplied documentation and cite page URLs.
        Search for missing details before answering.""",
        context=docs.context(include_previous_query=True, expansion_timeout=2),
        tools=[search],
    )

    result = search.invoke(query="Session storage", alternatives=["session_id"])
    print(result.content)
    agent.print_response("How do I give an agent memory?", stream=True)
    agent.print_response("How do I clear it?", stream=True)
