"""Review shipping.py with Claude and Codex in parallel, then merge the findings.

The local agents inspect a temporary copy of the shipping project.
See README.md for setup and the expected results.
"""

import os
import shutil
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.workflow import Parallel, Step, Workflow

if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "project"
        shutil.copytree(
            Path(__file__).resolve().parents[1] / "data" / "sample_project", workspace
        )

        claude_reviewer = ClaudeAgent(
            id="claude-reviewer",
            name="Claude Reviewer",
            model="claude-sonnet-5-5",
            cwd=str(workspace),
            system_prompt=f"Use Read to inspect files in {workspace}. Return proposed changes as text.",
            tools=["Read"],
            allowed_tools=["Read"],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
            db=db,
        )
        codex_reviewer = CodexAgent(
            id="codex-reviewer",
            name="Codex Reviewer",
            model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
            cwd=str(workspace),
            sandbox_mode="read-only",
            approval_mode="deny_all",
            reasoning_effort="low",
            db=db,
        )
        editor = Agent(
            id="review-editor",
            name="Review Editor",
            model="openai:gpt-6.1-terra",
            instructions=(
                "You receive two code reviews. Merge them into one list of at most four findings, "
                "noting which reviewer raised each one."
            ),
        )
        workflow = Workflow(
            id="parallel-review",
            name="Parallel Review",
            steps=[
                # Parallel accepts individual steps despite its list annotation.
                Parallel(claude_reviewer, codex_reviewer, name="reviews"),  # type: ignore[arg-type]
                Step(name="merge", agent=editor),
            ],
            db=db,
        )

        workflow.print_response(
            "Review shipping.py for edge cases in the shipping fee. Do not edit any files. "
            "List at most three findings, each in one sentence.",
            session_id="parallel-review-" + uuid4().hex[:8],
            stream=True,
        )
