"""Serve an analyst over HTTP and MCP with a read-only sample orders database."""

import sqlite3
from contextlib import asynccontextmanager, closing
from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, MCPConfig
from agno.run import RunStatus
from agno.tools.sql import SQLTools
from sqlalchemy import create_engine, event

WAREHOUSE = Path("tmp/metrics_desk/orders.db")


def prepare_orders() -> None:
    """Seed an empty orders table once, even when two processes start together."""
    WAREHOUSE.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(WAREHOUSE)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS orders (day TEXT, region TEXT, amount REAL)"
        )
        if conn.execute("SELECT 1 FROM orders LIMIT 1").fetchone():
            return
        conn.executemany(
            "INSERT INTO orders (day, region, amount) VALUES (?, ?, ?)",
            [
                ("2026-07-20", "emea", 120.00),
                ("2026-07-20", "us", 340.50),
                ("2026-07-21", "emea", 96.25),
                ("2026-07-21", "us", 512.00),
                ("2026-07-21", "apac", 78.40),
            ],
        )


@asynccontextmanager
async def lifespan(app):
    prepare_orders()
    try:
        yield
    finally:
        warehouse.dispose()


# mode=ro is enforced by the SQLite driver, below the agent and below the SQL it
# writes. A write on this engine raises "attempt to write a readonly database".
warehouse = create_engine(f"sqlite:///file:{WAREHOUSE}?mode=ro&uri=true")

# mode=ro covers the database this engine opened. The authorizer covers the other
# doors into the file: ATTACH can re-open the same file read-write, and temp
# tables are writes the read-only flag allows.
SEALED = {
    sqlite3.SQLITE_ATTACH,
    sqlite3.SQLITE_DETACH,
    sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
    sqlite3.SQLITE_CREATE_TEMP_INDEX,
}


@event.listens_for(warehouse, "connect")
def seal_connection(connection, _record):
    connection.set_authorizer(
        lambda action, *_: (
            sqlite3.SQLITE_DENY if action in SEALED else sqlite3.SQLITE_OK
        )
    )


db = SqliteDb(db_file="tmp/metrics_desk.db")

analyst = Agent(
    id="analyst",
    name="Analyst",
    model="openai:gpt-6.1-terra",
    db=db,
    tools=[SQLTools(db_engine=warehouse)],
    instructions="""\
Use a read-only SQL query to answer questions about the orders table.
Include the measured amount and the query you ran.
If the data is missing or the query fails, say what you could not establish.
""",
)


async def ask_metrics(question: str) -> str:
    """Ask a question about the sample orders database."""
    run = await analyst.arun(question)
    # A failed run carries the provider's error text, which is this process's
    # business and not the caller's.
    if run.status != RunStatus.completed:
        return "The metrics desk could not answer that question."
    return run.content or ""


agent_os = AgentOS(
    id="metrics-desk",
    db=db,
    agents=[analyst],
    lifespan=lifespan,
    mcp=MCPConfig(tools=[ask_metrics], default_tools=False),
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
