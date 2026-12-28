"""Have Claude propose tests and Codex review them before the writer summarizes.

The local agents inspect a temporary copy of the shipping project.
See README.md for setup and the expected results.
"""

import os
import shutil
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "project"
        shutil.copytree(
            Path(__file__).resolve().parents[1] / "data" / "sample_project", workspace
        )

        engineer = ClaudeAgent(
            id="claude-engineer",
            name="Claude Engineer",
            role="Reads shipping.py and proposes test cases in text",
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
        reviewer = CodexAgent(
            id="codex-reviewer",
            name="Codex Reviewer",
            role="Checks proposed cases against shipping.py without changing files",
            model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
            cwd=str(workspace),
            sandbox_mode="read-only",
            approval_mode="deny_all",
            reasoning_effort="low",
            db=db,
        )
        writer = Agent(
            id="writer",
            name="Writer",
            role="Writes a three-line summary for a product manager",
            model="openai:gpt-6.1-terra",
        )
        team = Team(
            id="mixed-team",
            name="Mixed Team",
            model="openai:gpt-6.1-terra",
            # Team also supports external agents at runtime.
            members=[engineer, reviewer, writer],  # type: ignore[list-item]
            instructions="""\
Ask the Claude Engineer to read shipping.py and propose test cases.
Send the proposal to the Codex Reviewer to check against the code.
Ask the Writer to summarize the proposal and review.
""",
            add_history_to_context=True,
            db=db,
        )

        team.print_response(
            "Propose and review test cases for a $100 subtotal and a negative subtotal.",
            session_id="mixed-review",
            stream=True,
            show_member_responses=True,
        )
