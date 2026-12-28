"""Record each signed GitHub issue opening once, even after a restart."""

import sqlite3
from contextlib import closing
from os import environ

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.interfaces.github import GitHub, GitHubEvent
from fastapi import FastAPI


def receive(event: GitHubEvent) -> None:
    with closing(sqlite3.connect("deliveries.db")) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS deliveries "
            "(id TEXT PRIMARY KEY, repository TEXT, kind TEXT)"
        )
        connection.execute(
            "INSERT OR IGNORE INTO deliveries VALUES (?, ?, ?)",
            (event.delivery_id, event.repository, event.kind),
        )


def app() -> FastAPI:
    webhook = GitHub(
        handler=receive,
        repositories=environ["GITHUB_REPOSITORY"],
        events=["issues.opened"],
    )
    return AgentOS(
        db=SqliteDb(db_file="service.db"), interfaces=[webhook], telemetry=False
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
