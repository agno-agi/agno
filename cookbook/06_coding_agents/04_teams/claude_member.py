"""Ask Claude and a writer for a shipping test case, then revisit it.

The local agents inspect a temporary copy of the shipping project.
See README.md for setup and the expected results.
"""

import shutil
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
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
        writer = Agent(
            id="writer",
            name="Writer",
            role="Turns technical results into a two-line summary for a product manager",
            model="openai:gpt-6.1-terra",
        )
        team = Team(
            id="shipping-team",
            name="Shipping Team",
            model="openai:gpt-6.1-terra",
            # Team also supports external agents at runtime.
            members=[engineer, writer],  # type: ignore[list-item]
            instructions="""Delegate shipping questions to the Claude Engineer and summaries to the Writer.
Keep your final answer short.""",
            add_history_to_context=True,
            db=db,
        )

        session_id = "shipping-review"

        team.print_response(
            "Propose a test case for the $100 boundary in shipping.py and summarize the expected result.",
            session_id=session_id,
            stream=True,
            show_member_responses=True,
        )
        team.print_response(
            "Ask the engineer which boundary case it proposed and why.",
            session_id=session_id,
            stream=True,
            show_member_responses=True,
        )
