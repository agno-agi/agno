"""Draft support replies from ticket details in a local Codex service.

Start the service, then send two requests with the same session ID.
The second request can refer to the order described in the first.
"""

from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI

state_dir = Path("tmp/codex-support").resolve()
workspace = state_dir / "workspace"


@asynccontextmanager
async def lifespan(app: FastAPI):
    workspace.mkdir(parents=True, exist_ok=True)
    yield


db = SqliteDb(db_url=f"sqlite:///{state_dir}/runs.db")
agent = CodexAgent(
    id="support-agent",
    name="Support Assistant",
    model="gpt-6.1-terra",
    db=db,
    cwd=str(workspace),
    instructions="""\
Draft a short reply using only the ticket details in this conversation.
Do not use tools. Ask for any information you need.
""",
    sandbox_mode="read-only",
    approval_mode="deny_all",
)
agent_os = AgentOS(agents=[agent], db=db, lifespan=lifespan, telemetry=False)
app = agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=7777)
