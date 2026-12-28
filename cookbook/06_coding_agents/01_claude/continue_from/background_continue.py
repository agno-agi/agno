"""Follow a background continuation and read its stored result.

Claude describes FizzBuzz, then checks an example output file in a
background turn. No generated code is executed.
"""

import asyncio
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunOutput
from agno.run.background import await_background_runs
from agno.run.base import RunStatus

SESSION_ID = "background-continue"


async def main() -> None:
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "workspace"
        workspace.mkdir()

        agent = ClaudeAgent(
            id="continue-demo",
            model="claude-sonnet-5-5",
            db=db,
            cwd=workspace,
            tools=[],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
        )

        source = await agent.arun(
            "Explain the usual FizzBuzz rules in one sentence. Do not use tools.",
            session_id=SESSION_ID,
        )
        if source.status != RunStatus.completed:
            raise SystemExit(f"The first turn ended with {source.status.value}.")
        print(f"Source run {source.run_id}: {source.content}")

        # Only the follow-up needs to inspect the candidate output.
        (workspace / "output.txt").write_text(
            "1\n2\nFizz\n4\n5\nFizz\n", encoding="utf-8"
        )
        agent.tools = ["Read"]
        agent.allowed_tools = ["Read"]
        result = None
        try:
            async for item in agent.acontinue_run(
                run_id=source.run_id,
                session_id=SESSION_ID,
                input=f"Read {workspace / 'output.txt'}. Which line needs correcting?",
                background=True,
                stream=True,
                yield_run_output=True,
            ):
                if isinstance(item, RunOutput):
                    result = item
                else:
                    for line in item.splitlines():
                        if line.startswith("data: "):
                            event = json.loads(line[6:])
                            name = event.get("event")
                            if name == "ToolCallCompleted":
                                print("Completed tool:", event["tool"]["tool_name"])
                            elif name == "RunContent" and event.get("content"):
                                print(event["content"], end="", flush=True)
                            elif name in (
                                "RunStarted",
                                "RunCompleted",
                                "RunError",
                                "RunCancelled",
                            ):
                                print(f"\n{name}: {event.get('run_id')}")
        finally:
            # Finish writing the event stream before closing this script's loop.
            await await_background_runs()

        if result is None or not result.run_id or result.status != RunStatus.completed:
            raise SystemExit("The background review did not complete.")
        stored = await agent.aget_run_output(result.run_id, SESSION_ID)
        if stored is None:
            raise SystemExit("The follow-up was not found in SQLite.")
        print(f"Stored {stored.status.value} run from {stored.forked_from_run_id}")
        print(stored.content)


if __name__ == "__main__":
    asyncio.run(main())
