"""Move two sample runs into a session and back using an in-memory SQLite database."""

import asyncio
import json
from contextlib import closing

from agno.db.migrations.manager import MigrationManager
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.session import AgentSession


def write_sample_runs(db: SqliteDb) -> None:
    session = AgentSession(session_id="review", user_id="reader", agent_id="editor")
    db.upsert_session(session)
    drafts = [("first", "Draft"), ("second", "Revised draft")]
    for index, (run_id, content) in enumerate(drafts):
        run = RunOutput(
            run_id=run_id,
            agent_id=session.agent_id,
            session_id=session.session_id,
            content=content,
            status=RunStatus.completed,
        )
        db.upsert_run(
            run, session_id=session.session_id, user_id=session.user_id, run_index=index
        )


async def main() -> None:
    # The downgrade removes the runs table. Keep this exercise entirely in memory.
    with closing(SqliteDb(db_url="sqlite:///:memory:")) as db:
        write_sample_runs(db)
        manager = MigrationManager(db)
        print("Latest available schema", manager.latest_schema_version)

        await manager.down(target_version="2.5.6", table_type="sessions")
        with db.db_engine.connect() as connection:
            data: str = connection.exec_driver_sql(
                "SELECT runs FROM agno_sessions WHERE session_id = 'review'"
            ).scalar_one()
            print("Inside the session", [run["run_id"] for run in json.loads(data)])

        await manager.up(target_version="3.0.0", table_type="sessions")
        with db.db_engine.connect() as connection:
            ids: list[str] = list(
                connection.exec_driver_sql(
                    "SELECT run_id FROM agno_runs ORDER BY run_index"
                ).scalars()
            )
            print("Separate rows", ids)


if __name__ == "__main__":
    asyncio.run(main())
