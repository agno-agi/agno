"""Count active Pro subscriptions using a restricted PostgreSQL warehouse role."""

from os import environ

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.tools.sql import SQLTools
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

if __name__ == "__main__":
    app_url = environ["AGENT_DB_URL"]
    app = make_url(app_url)
    warehouse = make_url(environ["READONLY_WAREHOUSE_URL"])
    for url in (app, warehouse):
        if (
            url.drivername != "postgresql+psycopg"
            or not url.username
            or not url.database
        ):
            raise SystemExit(
                "Use postgresql+psycopg URLs with explicit roles and databases."
            )
    if app.username == warehouse.username or (
        app.host,
        app.port or 5432,
        app.database,
    ) == (warehouse.host, warehouse.port or 5432, warehouse.database):
        raise SystemExit("Use a separate warehouse database and read-only role.")

    # The role must only have read access to the sample data. SQLTools runs model-written SQL.
    engine = create_engine(
        warehouse, connect_args={"options": "-c default_transaction_read_only=on"}
    )
    try:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=PostgresDb(db_url=app_url),
            tools=[SQLTools(db_engine=engine)],
            instructions="""\
Inspect the available tables and columns before writing SQL.
A subscription is active when ended_at is null.
Run one SELECT and report the count and the exact query you used.
If you cannot query the table, explain why instead of guessing.""",
        )
        result = agent.run("How many active subscriptions are on the Pro plan?")
        result.raise_for_status()
        print("Tools used:", [call.tool_name for call in result.tools or []])
        print(result.content)
    finally:
        engine.dispose()
