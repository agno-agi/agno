"""Have LangDB calculate a movie rating from a small DuckDB table."""

import duckdb
from agno.agent import Agent
from agno.models.langdb import LangDB
from agno.tools.duckdb import DuckDbTools

if __name__ == "__main__":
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
            model=LangDB(id="llama3-1-70b-instruct-v1.0"),
            tools=[DuckDbTools(connection=connection, include_tools=["run_query"])],
        )
        agent.print_response(
            "Query movies(title, rating). What is the average rating, "
            "and which movie scored above it?",
            stream=True,
        )
