"""Hand a Claude test proposal to a writer and follow up in the same session.

The local agents inspect a temporary copy of the shipping project.
See README.md for setup and the expected results.
"""

import shutil
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.workflow import Step, Workflow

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
            model="openai:gpt-6.1-terra",
            instructions="Summarise the engineer's test proposal in three short lines for a product manager.",
        )
        workflow = Workflow(
            id="claude-step",
            name="Claude Step",
            steps=[
                Step(name="engineer", agent=engineer),
                Step(name="summary", agent=writer),
            ],
            db=db,
        )

        session_id = "claude-step-" + uuid4().hex[:8]

        workflow.print_response(
            "Read shipping.py and propose a test for the $100 boundary. Explain the expected fee.",
            session_id=session_id,
            stream=True,
        )
        workflow.print_response(
            "Which subtotal did your previous test case cover? Why that amount?",
            session_id=session_id,
            stream=True,
        )
