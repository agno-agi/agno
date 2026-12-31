"""Approve or decline a fixed directory listing in a temporary folder."""

from os import getenv
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool
from agno.tools.shell import ShellTools

if __name__ == "__main__":
    if not getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run the approval example.")
    with TemporaryDirectory() as folder:
        Path(folder, "report.txt").write_text("Sample report", encoding="utf-8")
        shell = ShellTools(base_dir=folder)

        @tool(requires_confirmation=True)
        def list_sample_files() -> str:
            """List file names in the example folder."""
            listing = shell.run_shell_command(["/bin/ls", "-1"])
            if listing.startswith("Error:"):
                raise RuntimeError("The sample directory listing failed.")
            return listing

        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=SqliteDb(db_url="sqlite:///:memory:"),
            tools=[list_sample_files],
            tool_call_limit=1,
            instructions="""\
Ask to list the sample files once. Report only the returned names.
If the reader declines, explain that the folder was not listed.
""",
        )
        run = agent.run("What files are in the sample folder?")
        if not run.is_paused:
            run.raise_for_status()
            raise RuntimeError("The agent skipped the approval request.")
        approved = False
        for request in run.active_requirements:
            answer = input("Run /bin/ls -1 in the sample folder? [y/N] ")
            if answer.strip().lower() == "y":
                request.confirm()
                approved = True
            else:
                request.reject("The user declined. Do not retry.")
        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
        run.raise_for_status()
        if run.is_paused:
            raise RuntimeError("Stopped after one approval round.")
        if approved and (not run.tools or any(t.tool_call_error for t in run.tools)):
            raise RuntimeError("Could not list the sample files.")
        print(run.content)
