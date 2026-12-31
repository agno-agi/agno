"""Ask Super Agent to delegate a shipping review to Codex or Claude.

Run from the repository root after authenticating the coding agents.
The manager and coding agent can both make paid calls.
"""

import argparse
import os
from contextlib import closing
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, OSManager

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewer", choices=["codex", "claude"])
    args = parser.parse_args()

    project = (
        Path(__file__).resolve().parents[2]
        / "06_coding_agents"
        / "data"
        / "sample_project"
    )
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = copytree(project, Path(folder) / "project")
        claude = ClaudeAgent(
            id="claude-engineer",
            name="Claude Engineer",
            model="claude-sonnet-5-5",
            cwd=str(workspace),
            tools=["Read"],
            allowed_tools=["Read"],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
            db=db,
        )
        codex = CodexAgent(
            id="codex-engineer",
            name="Codex Engineer",
            model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
            cwd=str(workspace),
            sandbox_mode="read-only",
            approval_mode="deny_all",
            db=db,
        )
        agent_os = AgentOS(
            db=db,
            agents=[claude, codex],
            manager=OSManager(model="openai:gpt-6.1-terra", access_docs=False),
            telemetry=False,
        )
        manager = agent_os.manager
        if manager is None:
            raise RuntimeError("Super Agent is disabled.")
        manager.print_response(
            f"List the registered agents, then ask {args.reviewer}-engineer to read "
            "shipping.py and orders.json without changing files or using the network. "
            "Explain why the boundary order ships for free.",
            user_id="sam",
            session_id="shipping-review",
        )
