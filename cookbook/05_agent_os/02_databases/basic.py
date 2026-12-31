"""Check how an agent inherits the AgentOS database in /config."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(
        id="agent-os-default-db",
        db_file="tmp/databases.db",
    )

    # Leave db unset so the agent inherits the AgentOS database.
    database_agent = Agent(
        id="database-agent",
        name="Database Agent",
        model="openai:gpt-6.1-terra",
        instructions="Answer questions concisely.",
    )

    agent_os = AgentOS(
        id="database-basics-os",
        description="AgentOS default-database inheritance with SQLite.",
        db=db,
        agents=[database_agent],
        auto_provision_dbs=True,
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
