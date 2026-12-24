"""Approve or reject a proposed edit, then inspect the resulting draft."""

from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.workspace import Workspace

if __name__ == "__main__":
    with (
        TemporaryDirectory() as folder,
        closing(SqliteDb(db_file=f"{folder}/runs.db")) as db,
    ):
        # Keep the run database outside the directory the agent can read.
        root = Path(folder) / "documents"
        root.mkdir()
        draft = root / "draft.md"
        draft.write_text("Pick up the maps at teh front desk.\n", encoding="utf-8")

        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=db,
            tools=[Workspace(root, allowed=["read"], confirm=["edit"])],
            tool_call_limit=3,
        )
        run = agent.run(
            "Read draft.md, then use edit_file to fix the typo. "
            "If the edit is declined, leave the draft alone."
        )

        if not run.is_paused:
            run.raise_for_status()
            raise RuntimeError("The agent did not propose an edit.")

        while run.is_paused:
            for requirement in run.active_requirements:
                edit = requirement.tool_execution
                if not requirement.needs_confirmation or not edit:
                    raise RuntimeError("Expected an edit confirmation.")
                print("Proposed edit", edit.tool_args)
                if input("Apply this edit? [y/N] ").strip().lower() == "y":
                    requirement.confirm()
                else:
                    requirement.reject("Leave the draft unchanged.")

            run = agent.continue_run(
                run_id=run.run_id,
                requirements=run.requirements,
            )

        run.raise_for_status()
        print(run.content)
        print("Final draft")
        print(draft.read_text(encoding="utf-8"))
