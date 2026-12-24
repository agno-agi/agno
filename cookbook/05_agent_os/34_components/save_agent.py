"""Save an agent to SQLite and print its version. Run get_agent.py to load it."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/components.db", id="components-db")

    agent = Agent(
        id="agno-agent",
        model="openai:gpt-6.1-terra",
        name="Agno Agent",
        db=db,
    )

    version = agent.save()
    if version is None:
        raise RuntimeError("Could not save the component.")
    print(f"Saved agent as version {version}")
