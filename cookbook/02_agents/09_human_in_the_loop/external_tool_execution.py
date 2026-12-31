"""Resume a paused run with filenames supplied by the application."""

from pathlib import Path

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@tool(external_execution=True)
def list_sample_files() -> str:
    """List filenames in the cookbook sample folder."""
    raise NotImplementedError("The application supplies this result.")


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[list_sample_files],
        instructions="Use list_sample_files to find the CSV file.",
    )
    run = agent.run("Which of the sample files is a CSV?")
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_external_execution:
                folder = Path(__file__).resolve().parents[2] / "99_docs/sdk/setup/data"
                names = sorted(path.name for path in folder.iterdir() if path.is_file())
                print("Sample files", names)
                request.set_external_execution_result("\n".join(names))

        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )

    run.raise_for_status()
    print(run.content)
