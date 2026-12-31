"""Have LangDB calculate a movie rating from a small DuckDB table."""

from os import environ

from agno.agent import Agent
from agno.models.langdb import LangDB

if __name__ == "__main__":
    import duckdb
    from agno.tools.duckdb import DuckDbTools

    # Keep queries in memory and disable access to external files and URLs.
    with duckdb.connect(
        config={"enable_external_access": "false", "lock_configuration": "true"}
    ) as connection:
        connection.execute("""
            CREATE TABLE movies AS
            SELECT * FROM (VALUES
                ('Rain Taxi', 7), ('After the Bell', 8), ('Cloud Station', 9)
            ) AS sample(title, rating)
        """)
        agent = Agent(
            model=LangDB(id=environ["LANGDB_MODEL_ID"]),
            tools=[DuckDbTools(connection=connection, include_tools=["run_query"])],
        )
        agent.print_response(
            "Query movies(title, rating). What is the average rating, "
            "and which movie scored above it?",
            stream=True,
        )
