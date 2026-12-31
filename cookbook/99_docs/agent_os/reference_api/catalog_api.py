"""Save a draft component in an AgentOS catalog without running a model."""

from os import getenv

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    if len(getenv("OS_SECURITY_KEY", "").strip()) < 24:
        raise ValueError(
            "Set OS_SECURITY_KEY to a random token of at least 24 characters."
        )

    catalog = SqliteDb(db_file="tmp/reference-catalog.db")
    return AgentOS(db=catalog, telemetry=False).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
