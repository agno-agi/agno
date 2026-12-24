"""Read a release checklist and return a typed object with Claude.

Run with --stream to see completed tool events. Compare the Read call with
the parsed result. Claude's internal structured output step stays out of the
public tool history.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunOutput, ToolCallCompletedEvent
from agno.run.base import RunStatus
from pydantic import BaseModel


# The schema needs an object at its root. Put the list inside a field.
class ReleaseChecklist(BaseModel):
    owner: str
    tasks: list[str]


def show_result(run: RunOutput) -> None:
    if run.status != RunStatus.completed or not isinstance(
        run.content, ReleaseChecklist
    ):
        raise SystemExit(f"No validated checklist. Run status: {run.status.value}")
    print("Recorded tools:", [tool.tool_name for tool in run.tools or []])
    print(run.content.model_dump_json(indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print tool events as they finish."
    )
    args = parser.parse_args()

    with TemporaryDirectory() as workspace:
        root = Path(workspace)
        (root / "release.txt").write_text(
            "Nina owns the release. Run the unit tests and update the changelog.",
            encoding="utf-8",
        )
        agent = ClaudeAgent(
            id="release-checklist",
            model="claude-sonnet-5-5",
            cwd=workspace,
            db=SqliteDb(db_file=str(root / "runs.db")),
            tools=["Read"],
            allowed_tools=["Read"],
            permission_mode="dontAsk",
            setting_sources=[],
            strict_mcp_config=True,
            output_schema=ReleaseChecklist,
        )
        prompt = "Read release.txt and extract the owner and tasks. Do not perform the tasks."
        if args.stream:
            for event in agent.run(prompt, stream=True, yield_run_output=True):
                if isinstance(event, ToolCallCompletedEvent) and event.tool:
                    print("Completed tool:", event.tool.tool_name)
                elif isinstance(event, RunOutput):
                    show_result(event)
        else:
            show_result(agent.run(prompt))
