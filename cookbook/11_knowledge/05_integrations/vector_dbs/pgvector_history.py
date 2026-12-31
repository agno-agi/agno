"""Search a recipe in PgVector and recall the first question from a PostgreSQL session."""

from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.search import SearchType

DB_URL = "postgresql+psycopg://ai:ai@localhost:5532/ai"


if __name__ == "__main__":
    from agno.db.postgres import PostgresDb
    from agno.vectordb.pgvector import PgVector
    from sqlalchemy.schema import CreateSchema

    # Keep session history separate from any existing Agno tables.
    schema = f"recipe_chat_{uuid4().hex}"
    print("Session schema:", schema)
    db = PostgresDb(db_url=DB_URL, db_schema=schema)
    with db.db_engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    store = PgVector(
        db=db, schema=schema, table_name="recipes", search_type=SearchType.hybrid
    )
    knowledge = Knowledge(vector_db=store)
    try:
        knowledge.insert(
            name="Galangal soup",
            text_content="Simmer the chicken and galangal in coconut milk. Take the soup off the heat before adding lime juice.",
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            search_knowledge=True,
            db=db,
            session_id="soup",
            read_chat_history=True,
            instructions="""\
Search the recipes for cooking questions.
Use the chat history tool to recall earlier questions.""",
        )
        first = agent.run("When should I add lime juice to galangal soup?")
        first.raise_for_status()
        if not first.references:
            raise SystemExit("No recipe retrieved. Check the search call.")
        print("Recipe answer:", first.content)

        second = agent.run("What was my last question?")
        second.raise_for_status()
        if not any(tool.tool_name == "get_chat_history" for tool in second.tools or []):
            raise SystemExit("The agent did not consult the chat history.")
        print("From session history:", second.content)
    finally:
        store.drop()
        db.close()
