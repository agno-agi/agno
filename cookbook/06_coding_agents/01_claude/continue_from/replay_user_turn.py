"""Replay a Claude prompt after a change, then rewrite it.

The original and replayed prompts are identical. The workspace changes
between them. The final branch asks a different question from message zero.
"""

import asyncio
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus

SESSION_ID = "replay-user-turn"


async def main() -> None:
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "workspace"
        workspace.mkdir()
        (workspace / "roadmap.md").write_text(
            "# Roadmap\n- Ship the trial\n- Review feedback\n", encoding="utf-8"
        )
        agent = ClaudeAgent(
            id="continue-demo",
            model="claude-sonnet-5-5",
            db=db,
            cwd=workspace,
            tools=["Glob", "Read"],
            allowed_tools=["Glob", "Read"],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
            system_prompt=f"Inspect the Markdown files in {workspace}.",
        )

        source = await agent.arun(
            "Use Glob to list the *.md files here. Reply with just their names.",
            session_id=SESSION_ID,
        )
        if source.status != RunStatus.completed:
            raise SystemExit(f"File listing ended with {source.status.value}.")
        print(f"Original {source.run_id}: {source.content}")

        (workspace / "retro.md").write_text(
            "# Retro\n- Review the launch\n", encoding="utf-8"
        )

        # Omitting input reuses the stored prompt against the current files.
        replay = await agent.acontinue_run(
            run_id=source.run_id,
            session_id=SESSION_ID,
            continue_from="last_user",
            fork=True,
        )
        if replay.status != RunStatus.completed:
            raise SystemExit(f"Replay ended with {replay.status.value}.")
        print(f"Replay from {replay.forked_from_run_id}: {replay.content}")

        rewrite = await agent.acontinue_run(
            run_id=source.run_id,
            session_id=SESSION_ID,
            continue_from=0,
            fork=True,
            input="Read the Markdown files in this folder. Count the bullet points in each.",
        )
        if rewrite.status != RunStatus.completed:
            raise SystemExit(f"Rewrite ended with {rewrite.status.value}.")
        print(
            f"Rewrite at message {rewrite.forked_from_message_index}: {rewrite.content}"
        )


if __name__ == "__main__":
    asyncio.run(main())
