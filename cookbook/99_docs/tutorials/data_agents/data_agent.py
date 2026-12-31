"""Retrieve a validated query, then count active subscriptions using a read-only role."""

import os

from agno.agent import Agent
from agno.tools.sql import SQLTools
from sqlalchemy.engine import make_url


def connections() -> tuple[str, SQLTools]:
    """Keep the writable application database separate from the analytics role."""
    app_url = os.environ["AGENT_DB_URL"]
    warehouse_url = os.environ["READONLY_WAREHOUSE_URL"]
    app, warehouse = make_url(app_url), make_url(warehouse_url)
    if any(
        url.drivername != "postgresql+psycopg" or not url.username
        for url in (app, warehouse)
    ):
        raise ValueError("Provide two postgresql+psycopg URLs with explicit roles.")
    if app.username == warehouse.username or (
        app.host,
        app.port or 5432,
        app.database,
    ) == (
        warehouse.host,
        warehouse.port or 5432,
        warehouse.database,
    ):
        raise ValueError(
            "Use a separate database and read-only role for the warehouse."
        )
    return app_url, SQLTools(db_url=warehouse_url)


if __name__ == "__main__":
    from uuid import uuid4

    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.pgvector import PgVector

    app_url, warehouse = connections()
    store = PgVector(
        table_name=f"subscription_rules_{uuid4().hex[:16]}", db_url=app_url
    )
    if store.exists():
        raise SystemExit(
            "The generated table already exists. Run again for a new name."
        )
    print("Application table:", store.table_name)
    knowledge = Knowledge(vector_db=store)
    try:
        knowledge.insert(
            name="Active subscriptions",
            text_content=(
                "A subscription is active when ended_at IS NULL. "
                "Validated query: SELECT plan, count(*) FROM subscriptions "
                "WHERE ended_at IS NULL GROUP BY plan."
            ),
        )
        if not store.get_count():
            raise SystemExit("No rule indexed. Check AGENT_DB_URL and OPENAI_API_KEY.")
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[warehouse],
            knowledge=knowledge,
            search_knowledge=True,
            instructions="""\
Search for the active subscription rule before writing SQL.
Use one read-only SELECT and report the count and the query.
If the rule or the query result is missing, explain what is missing.""",
        )
        answer = agent.run("How many active subscriptions are on the Pro plan?")
        answer.raise_for_status()
        tools = [call.tool_name for call in answer.tools or []]
        print("Tools used:", tools)
        if not answer.references or not answer.references[0].references:
            raise SystemExit("The agent did not retrieve the subscription rule.")
        if "run_sql_query" not in tools:
            raise SystemExit("The agent did not query the warehouse.")
        print(answer.content)
    finally:
        store.drop()
