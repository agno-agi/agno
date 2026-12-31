"""Approve a reusable view over a sample subscription table."""

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool

CREATE_VIEW = """CREATE VIEW active_subscriptions AS
SELECT plan, COUNT(*) AS subscribers
FROM subscriptions
WHERE ended_at IS NULL
GROUP BY plan"""


def main() -> None:
    with TemporaryDirectory() as folder:
        warehouse = Path(folder) / "sample.db"
        with closing(sqlite3.connect(warehouse)) as db:
            db.executescript("""
                CREATE TABLE subscriptions (plan TEXT, ended_at TEXT);
                INSERT INTO subscriptions VALUES
                    ('Pro', NULL), ('Pro', NULL), ('Pro', '2025-04-30'), ('Starter', NULL);
            """)

        @tool(requires_confirmation=True)
        def create_subscription_view() -> str:
            """Create the approved view of active subscriptions by plan."""
            with closing(sqlite3.connect(warehouse)) as db:
                db.execute(CREATE_VIEW)
                db.commit()
            return "Created active_subscriptions."

        engineer = Agent(
            model="openai:gpt-6.1-terra",
            db=SqliteDb(db_url="sqlite:///:memory:"),
            tools=[create_subscription_view],
            tool_call_limit=1,
            instructions="""Call create_subscription_view once to create the view.
Report the result. If approval is declined, do not retry.""",
        )
        result = engineer.run("Create the active subscriptions view.")
        if not result.is_paused:
            result.raise_for_status()
            raise RuntimeError("The agent did not request approval for the view.")

        print(CREATE_VIEW)
        for request in result.active_requirements:
            if input("Create this view? [y/N] ").strip().lower() == "y":
                request.confirm()
            else:
                request.reject("The user declined the view.")

        result = engineer.continue_run(
            run_id=result.run_id,
            session_id=result.session_id,
            requirements=result.requirements,
        )
        result.raise_for_status()
        print(result.content)

        with closing(sqlite3.connect(warehouse)) as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='view' AND name='active_subscriptions'"
            ).fetchone():
                print("No view was created.")
                return
            for plan, count in db.execute(
                "SELECT plan, subscribers FROM active_subscriptions ORDER BY plan"
            ):
                print(plan, count)


if __name__ == "__main__":
    main()
