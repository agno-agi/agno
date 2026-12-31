"""Inspect what happens to a file attachment after two Claude turns.

Compare the default cleanup with --keep. The second turn receives no file
argument and uses a different workspace. Both workspaces are temporary.
"""

import argparse
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.media import File
from agno.run.agent import RunOutput
from agno.run.base import RunStatus


def make_agent(workspace: Path, db: SqliteDb, keep: bool) -> ClaudeAgent:
    workspace.mkdir()
    return ClaudeAgent(
        id="attachment-demo",
        model="claude-sonnet-5-5",
        cwd=workspace,
        db=db,
        keep_uploads=keep,
        tools=["Read"],
        allowed_tools=["Read"],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
        max_turns=4,
    )


def report(result: RunOutput, workspace: Path) -> None:
    if result.status != RunStatus.completed:
        raise SystemExit(f"Review ended with {result.status.value}.")
    print(f"{workspace.name}: {result.content}")
    paths = [
        (tool.tool_args or {}).get("file_path")
        for tool in result.tools or []
        if tool.tool_name == "Read" and not tool.tool_call_error
    ]
    print("Recorded reads:", paths)
    if not paths:
        print(
            "No successful Read recorded. The answer alone cannot confirm a file read."
        )
    staged = workspace / ".agno/uploads"
    print(
        "Files left after the turn:", [p.name for p in staged.rglob("*") if p.is_file()]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--keep", action="store_true", help="Keep staged files until the demo exits."
    )
    args = parser.parse_args()

    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        first = Path(folder) / "first"
        sender = make_agent(first, db, args.keep)
        notes = File(
            content=b"Owner: Priya Raman\nCodename: tangerine-88\n",
            filename="notes.txt",
            mime_type="text/plain",
        )
        original = sender.run(
            "Use Read to open the attached notes and give just the owner's name.",
            session_id="release",
            files=[notes],
        )
        report(original, first)

        # The session retains the bytes even when the staged file was removed.
        second = Path(folder) / "second"
        reader = make_agent(second, db, args.keep)
        follow_up = reader.run(
            "Use Read to reopen notes.txt at its current path. Give the codename.",
            session_id="release",
        )
        report(follow_up, second)
