"""
AgentOS Default Database
========================

Pass a database to AgentOS once and every listed agent, team, or workflow that
does not define its own database inherits it. AgentOS provisions the database
tables during startup when auto_provision_dbs is enabled.

Prerequisites: OPENAI_API_KEY is needed only for agent runs
Run: .venvs/demo/bin/python cookbook/05_agent_os/02_databases/basic.py
Try: Open http://localhost:7777/config and compare the OS and agent db IDs
"""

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
