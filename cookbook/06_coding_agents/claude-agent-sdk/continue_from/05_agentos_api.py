"""Read two sales reports and fork a Claude run at the first checkpoint."""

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
        id="continue-demo",
        name="Continue Demo",
        model="claude-sonnet-5-5",
        db=db,
        cwd=str(workspace),
        tools=["Read"],
        allowed_tools=["Read"],
        system_prompt=f"Read the sales reports in {workspace}. Only use files in this folder.",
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
        (workspace / "monday.csv").write_text("region,amount\nnorth,120\nsouth,80\n")
        (workspace / "tuesday.csv").write_text(
            "region,amount\neast,200\nwest,45\nnorth,55\n"
        )
        uvicorn.run(app(db, workspace), host="127.0.0.1", port=7777)
