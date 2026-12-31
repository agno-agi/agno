"""Serve Claude locally or run one background cancellation example with --demo.

Request cancellation on the first text event. A fast run may finish before
the request takes effect, so read the stored status after the stream closes.
"""

import argparse
import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.run.base import RunStatus
from fastapi import FastAPI

SERVER_DIR = Path("tmp").resolve()
SESSION_ID = "shipping-checks"


def make_agent(db: SqliteDb, workspace: Path) -> ClaudeAgent:
    return ClaudeAgent(
        id="claude-agent-sdk-background",
        name="Claude Background",
        db=db,
        cwd=str(workspace),
        model="claude-sonnet-5-5",
        tools=[],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    SERVER_DIR.mkdir(exist_ok=True)
    yield


db = SqliteDb(db_url=f"sqlite:///{SERVER_DIR}/claude-agent-sdk-background.db")
agent = make_agent(db, Path(__file__).resolve().parents[1] / "data" / "sample_project")
agent_os = AgentOS(agents=[agent], lifespan=lifespan, telemetry=False)
app = agent_os.get_app()


async def cancel_on_text(worker: ClaudeAgent, run_id: str) -> None:
    requested = False
    async for chunk in worker.arun(
        "List ten test cases for free shipping on orders of $100 or more. "
        "Explain each case in one sentence. Do not use tools.",
        session_id=SESSION_ID,
        run_id=run_id,
        background=True,
        stream=True,
    ):
        if requested:
            continue
        for line in chunk.splitlines():
            if line.startswith("data: "):
                event = json.loads(line[6:])
                if event.get("event") == "RunContent" and event.get("content"):
                    print("Received the first text. Requesting cancellation.")
                    await worker.acancel_run(run_id)
                    requested = True
                    break


async def run_demo(workspace: Path) -> None:
    local_db = SqliteDb(db_file=str(workspace / "runs.db"))
    worker = make_agent(local_db, workspace)
    run_id = str(uuid4())
    print("Background run:", run_id)
    try:
        await asyncio.wait_for(cancel_on_text(worker, run_id), timeout=120)
    except asyncio.TimeoutError:
        await asyncio.wait_for(worker.acancel_run(run_id), timeout=5)
        raise SystemExit(
            "Timed out waiting for the stream. Requested cancellation."
        ) from None

    # Read SQLite off the event loop so the stream can finish closing.
    stored = await asyncio.to_thread(worker.get_run_output, run_id, SESSION_ID)
    if stored is None:
        raise SystemExit("No saved run was found.")
    print("Stored status:", stored.status.value)
    if stored.status == RunStatus.completed:
        print("The answer finished before cancellation took effect.")
    elif stored.status != RunStatus.cancelled:
        raise SystemExit("The run stopped unexpectedly. Check the SDK configuration.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Cancel a local run without starting a server.",
    )
    if parser.parse_args().demo:
        with TemporaryDirectory() as directory:
            asyncio.run(run_demo(Path(directory)))
    else:
        agent_os.serve(app=app, host="127.0.0.1", port=7777)
