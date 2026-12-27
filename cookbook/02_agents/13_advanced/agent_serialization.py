"""Recreate an agent from a dictionary and load the same version from SQLite."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        id="release-editor",
        name="Release editor",
        model="openai:gpt-6.1-terra",
        instructions="""Rewrite the supplied release note as one sentence.
Keep every version number and date.""",
    )
    recreated = Agent.from_dict(agent.to_dict())
    print("From a dictionary:", recreated.name, recreated.instructions)

    db = SqliteDb(db_url="sqlite:///:memory:")
    version = agent.save(db=db)
    if version is None:
        raise RuntimeError("Could not save the release editor.")

    loaded = Agent.load(id="release-editor", db=db, version=version)
    if loaded is None:
        raise RuntimeError("Could not load the saved version.")
    print("From SQLite, version", version)
    print(loaded.name, loaded.instructions)
