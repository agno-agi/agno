"""Compact a native Codex thread and check what the next turn remembers.

The local thread files and the Agno session must both remain available.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus

SESSION_ID = "release-review"


def ask(agent: CodexAgent, prompt: str) -> None:
    result = agent.run(prompt, session_id=SESSION_ID)
    if result.status != RunStatus.completed:
        raise SystemExit(f"Codex run {result.run_id} ended with {result.status.value}")
    print(result.content)


if __name__ == "__main__":
    with TemporaryDirectory() as workspace:
        agent = CodexAgent(
            id="release-reviewer",
            model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
            sandbox_mode="read-only",
            approval_mode="deny_all",
            instructions="""\
Use only the release details in this conversation.
Keep your answers short and do not run commands.
""",
            db=SqliteDb(db_file=str(Path(workspace) / "runs.db")),
            cwd=workspace,
        )

        ask(agent, "Remember the release codename ember-kite-42. Reply with OK.")
        log = "\n".join(
            f"Check {n}: retry test for build {n} passed on Linux and macOS."
            for n in range(1, 241)
        )
        ask(agent, "Summarize this test log in one sentence.\n" + log)
        ask(agent, "Write a one-line release note that includes the codename.")

        # Wait for each turn to finish before compacting its native thread.
        if not agent.compact(SESSION_ID):
            raise SystemExit("No resumable Codex thread was available to compact.")
        print("Thread compacted. Checking the release codename.")
        ask(agent, "What was the release codename? Reply with just the codename.")
