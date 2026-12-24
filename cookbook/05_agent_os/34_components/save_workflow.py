"""Save a two-step workflow to SQLite. Run get_workflow.py to load it."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/components.db", id="components-db")

    analyst = Agent(
        id="release-analyst",
        name="Release Analyst",
        model="openai:gpt-6.1-terra",
        role="Extract the key change and who it helps from the supplied release note.",
    )
    writer = Agent(
        id="release-writer",
        name="Release Writer",
        model="openai:gpt-6.1-terra",
        role="Turn the findings into a short post for customers.",
    )

    research_step = Step(
        name="Research Step",
        agent=analyst,
    )

    content_planning_step = Step(
        name="Content Planning Step",
        agent=writer,
    )

    content_creation_workflow = Workflow(
        id="content-creation-workflow",
        name="Content Creation Workflow",
        description="Turn a release note into a short post.",
        db=db,
        steps=[research_step, content_planning_step],
    )

    version = content_creation_workflow.save(db=db)
    if version is None:
        raise RuntimeError("Could not save the component.")
    print(f"Saved workflow as version {version}")
