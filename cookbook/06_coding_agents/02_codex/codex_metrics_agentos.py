"""Compare Codex usage across two runs, a session and the AgentOS metrics page."""

from contextlib import closing
from os import getenv
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app(db: SqliteDb, workspace: Path) -> FastAPI:
    agent = CodexAgent(
        id="codex-metrics",
        name="Codex Metrics",
        model=getenv("CODEX_MODEL", "gpt-6.1-terra"),
        db=db,
        cwd=str(workspace),
        sandbox_mode="read-only",
        approval_mode="deny_all",
    )
    return AgentOS(agents=[agent], db=db).get_app()


if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "workspace"
        workspace.mkdir()
        uvicorn.run(app(db, workspace), host="127.0.0.1", port=7777)
