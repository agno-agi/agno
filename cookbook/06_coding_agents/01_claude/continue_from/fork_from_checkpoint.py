"""Fork a Claude conversation after the first sales report.

The two reads should produce separate checkpoints. Compare what the branch
knows with the complete report saved by the script after both reads.
"""

import asyncio
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.os.checkpoints import list_run_checkpoints
from agno.run.base import RunStatus

SESSION_ID = "fork-from-checkpoint"


async def main() -> None:
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "workspace"
        workspace.mkdir()
        (workspace / "count.txt").write_text("Orders received: 5", encoding="utf-8")
        (workspace / "total.txt").write_text("Sales: $500", encoding="utf-8")
        agent = ClaudeAgent(
            id="continue-demo",
            model="claude-sonnet-5-5",
            db=db,
            cwd=workspace,
            tools=["Read"],
            allowed_tools=["Read"],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
            system_prompt=f"Read the reports in {workspace}.",
        )

        source = await agent.arun(
            """\
Read count.txt first and wait for its result. Then read total.txt.
Report the order count and total sales. Read one file at a time.
""",
            session_id=SESSION_ID,
        )
        if source.status != RunStatus.completed:
            raise SystemExit(f"Sales report ended with {source.status.value}.")
        summary = workspace / "summary.txt"
        summary.write_text(str(source.content), encoding="utf-8")
        print("Original report:", source.content)

        # A parallel batch forms one checkpoint, even if it read both files.
        steps = [
            row
            for row in list_run_checkpoints(source)
            if row["reason"] == "checkpoint" and row["message_role"] == "tool"
        ]
        for step in steps:
            print(f"Message {step['message_index']}: {step['message_preview']}")
        if not steps:
            raise SystemExit("No tool checkpoint was saved. Check the file reads.")
        if len(steps) == 1:
            print("Only one checkpoint. The branch may know both figures.")

        # Disable tools so the branch can only use the retained messages.
        agent.tools = []
        agent.allowed_tools = []
        index = steps[0]["message_index"]
        branch = await agent.acontinue_run(
            run_id=source.run_id,
            session_id=SESSION_ID,
            continue_from=index,
            fork=True,
            input="Give the order count and sales total. Use 'unknown' for missing data.",
        )
        if branch.status != RunStatus.completed:
            raise SystemExit(f"Branch ended with {branch.status.value}.")
        print(f"Branch at message {branch.forked_from_message_index}: {branch.content}")
        print("Report still on disk:", summary.read_text(encoding="utf-8"))


if __name__ == "__main__":
    asyncio.run(main())
