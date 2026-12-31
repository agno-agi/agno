"""Choose SQLite table names and inspect the tables created by a run."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from sqlalchemy import inspect

if __name__ == "__main__":
    db = SqliteDb(
        db_file="tmp/storage/custom_tables.db",
        session_table="travel_sessions",
        runs_table="travel_runs",
    )
    agent = Agent(model="openai:gpt-6.1-terra", db=db)
    result = agent.run("Name one Lisbon neighborhood to explore by tram.")
    result.raise_for_status()
    print(result.content)

    tables = inspect(db.db_engine).get_table_names()
    print(
        "Travel tables:", sorted(name for name in tables if name.startswith("travel_"))
    )
