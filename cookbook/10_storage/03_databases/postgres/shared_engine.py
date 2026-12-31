"""Share a PostgreSQL engine with a filesystem without opening a connection."""

from os import getenv

from agno.db.postgres import PostgresDb, create_postgres_engine
from agno.fs.db import DbFileSystem

if __name__ == "__main__":
    engine = create_postgres_engine(
        getenv("STORAGE_POSTGRES_URL", "postgresql://localhost:5532/ai"),
        pool_size=5,
        max_overflow=5,
        connect_args={"connect_timeout": 5},
    )
    db = PostgresDb(id="shared-postgres", db_engine=engine)
    files = DbFileSystem(db=db, table_name="agent_files", db_schema="ai")
    print("Filesystem shares the database engine:", files.db_engine is db.db_engine)
