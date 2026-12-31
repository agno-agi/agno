"""Give each lesson or server process its own temporary SQLite database."""

from collections.abc import Iterator
from contextlib import closing, contextmanager
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb


@contextmanager
def lesson_db() -> Iterator[SqliteDb]:
    with TemporaryDirectory() as folder:
        with closing(SqliteDb(db_file=f"{folder}/gemini.db")) as db:
            yield db
