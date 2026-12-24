"""Save a team and its members to SQLite. Run get_team.py to load it."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/components.db", id="components-db")

    researcher = Agent(
        id="researcher-agent",
        name="Researcher",
        model="openai:gpt-6.1-terra",
        role="Research and gather information",
    )

    writer = Agent(
        id="writer-agent",
        name="Writer",
        model="openai:gpt-6.1-terra",
        role="Write content based on research",
    )

    content_team = Team(
        id="content-team",
        name="Content Creation Team",
        model="openai:gpt-6.1-terra",
        members=[researcher, writer],
        description="A team that researches and creates content",
        db=db,
    )

    version = content_team.save()
    if version is None:
        raise RuntimeError("Could not save the component.")
    print(f"Saved team as version {version}")
