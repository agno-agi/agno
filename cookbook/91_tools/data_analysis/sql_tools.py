"""Discover a sample SQLite table and inspect its columns with SQLTools."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.sql import SQLTools

    with TemporaryDirectory() as folder:
        database = Path(folder) / "books.db"
        catalog = SQLTools(db_url=f"sqlite:///{database}", enable_run_sql_query=False)
        try:
            with catalog.db_engine.begin() as connection:
                connection.exec_driver_sql(
                    "CREATE TABLE books (title TEXT, pages INTEGER)"
                )
                connection.exec_driver_sql(
                    "INSERT INTO books VALUES ('The Long Walk', 180), ('Night Map', 220)"
                )

            def sample_books() -> str:
                """Read two sample rows with a fixed query."""
                return catalog.run_sql_query(
                    "SELECT title, pages FROM books ORDER BY pages LIMIT 2"
                )

            agent = Agent(
                model="openai:gpt-6.1-terra",
                tools=[catalog, sample_books],
                instructions="""\
List the tables and describe the columns before reading the sample rows.
Explain what each column holds and cite both titles.
""",
            )
            result = agent.run("What is in this database? Which book is longer?")
            result.raise_for_status()
            if not result.tools:
                raise RuntimeError("The agent skipped the database inspection.")
            print(result.content)
        finally:
            catalog.db_engine.dispose()
