"""Store wiki sessions in the local data directory."""

from functools import cache
from pathlib import Path

from agno.db.sqlite import SqliteDb

DB_ID = "demo-db"
DB_FILE = str(Path(__file__).parent / "data" / "demo.db")


@cache
def get_db() -> SqliteDb:
    """Share one SQLite handle across the agents, server and evaluations."""
    return SqliteDb(id=DB_ID, db_file=DB_FILE)
