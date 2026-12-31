"""Save a two-step workflow in temporary SQLite storage and reload it by label."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        instructions="List three key facts about the topic.",
    )
    writer = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Summarize the findings in a paragraph for a beginner.",
    )

    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "workflows.db"))
        workflow = Workflow(
            id="research-brief",
            name="Research brief",
            db=db,
            steps=[
                Step(name="Research", agent=researcher),
                Step(name="Write", agent=writer),
            ],
        )
        config = workflow.to_dict()
        print("Saving:", config["name"])
        version = workflow.save(db=db, label="draft")
        print("Saved version:", version)

        restored = Workflow.load(id="research-brief", db=db, label="draft")
        if restored is None:
            raise RuntimeError("Could not load the saved draft")
        print("Restored:", restored.name)
        print("Steps:", [step.name for step in restored.steps])
