"""Route change proposals to Claude and shipping questions to Codex.

The local agents inspect a temporary copy of the shipping project.
See README.md for setup and the expected results.
"""

import os
import shutil
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.sqlite import SqliteDb
from agno.workflow import Router, Step, StepInput, Workflow
from agno.workflow.router import WorkflowSteps

if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        workspace = Path(folder) / "project"
        shutil.copytree(
            Path(__file__).resolve().parents[1] / "data" / "sample_project", workspace
        )

        change = Step(
            name="change",
            agent=ClaudeAgent(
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
            ),
        )
        question = Step(
            name="question",
            agent=CodexAgent(
                id="codex-reader",
                name="Codex Reader",
                model=os.getenv("CODEX_MODEL", "gpt-6.1-terra"),
                cwd=str(workspace),
                sandbox_mode="read-only",
                approval_mode="deny_all",
                reasoning_effort="low",
                db=db,
            ),
        )

        def route(step_input: StepInput) -> WorkflowSteps:
            """Send proposed changes to Claude and questions to Codex."""
            text = str(step_input.input).lower()
            return [change] if text.startswith(("add", "change", "fix")) else [question]

        workflow = Workflow(
            id="router-step",
            name="Router Step",
            steps=[Router(name="route", selector=route, choices=[change, question])],
            db=db,
        )

        session_id = "router-step-" + uuid4().hex[:8]
        workflow.print_response(
            "What does shipping_fee return for a subtotal of 100? Answer in one sentence.",
            session_id=session_id,
            stream=True,
        )
        workflow.print_response(
            "Add a proposed docstring example to shipping_fee showing the fee for a subtotal of 40. "
            "Reply with the new docstring only.",
            session_id=session_id,
            stream=True,
        )
