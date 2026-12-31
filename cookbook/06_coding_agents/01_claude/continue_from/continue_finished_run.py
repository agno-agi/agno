"""Continue a finished Claude run with a follow-up about its code.

The follow-up names neither the function nor its example. Inspect the two
answers and the stored parent ID. The code stays in the conversation.
"""

import asyncio
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus

SESSION_ID = "continue-finished-run"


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
            """\
Write a Python function slugify(text) that lowercases a string,
replaces runs of non-alphanumeric characters with one hyphen, and strips
leading and trailing hyphens. Show the expected output for 'Hello, World!'.
""",
            session_id=SESSION_ID,
        )
        if source.status != RunStatus.completed:
            raise SystemExit(f"Original request ended with {source.status.value}.")
        print(f"Original run {source.run_id}")
        print(source.content)

        # The default boundary is the end of the stored conversation.
        follow_up = await agent.acontinue_run(
            run_id=source.run_id,
            session_id=SESSION_ID,
            input="Give three test cases for that function, including your example.",
        )
        if follow_up.status != RunStatus.completed:
            raise SystemExit(f"Follow-up ended with {follow_up.status.value}.")
        print(f"Follow-up {follow_up.run_id} from {follow_up.forked_from_run_id}")
        print(f"Kept messages: {follow_up.forked_from_message_index}")
        print(follow_up.content)

        session = await agent.aget_session(SESSION_ID)
        if session:
            print("Saved runs:", [run.run_id for run in session.runs or []])


if __name__ == "__main__":
    asyncio.run(main())
