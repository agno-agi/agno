"""Compare Claude usage across two runs, a session and the AgentOS metrics page."""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app(db: SqliteDb, workspace: Path) -> FastAPI:
    agent = ClaudeAgent(
        id="claude-metrics",
        name="Claude Metrics",
        model="claude-sonnet-5-5",
        db=db,
        cwd=str(workspace),
        tools=[],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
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
