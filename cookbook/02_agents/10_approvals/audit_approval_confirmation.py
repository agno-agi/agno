"""Compare audit records for an approved draft and a rejected draft."""

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.tools import tool


@approval(type="audit")
@tool(requires_confirmation=True)
def publish_draft(title: str) -> str:
    """Preview publication of a draft without sending it anywhere."""
    return f"Simulated publication of {title}"


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[publish_draft],
        db=db,
        instructions="""Use the publish_draft tool for the request.
Report its result or explain why it did not run.""",
    )

    for title, publish in [("Workshop Notes", True), ("Rough Outline", False)]:
        run = agent.run(f"Publish the draft called {title}.", session_id=title)
        if not run.is_paused:
            run.raise_for_status()
            raise RuntimeError("The draft did not reach review.")

        for request in run.active_requirements:
            if request.needs_confirmation:
                if publish:
                    request.confirm()
                else:
                    request.reject("This draft still needs editing.")

        result = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
        result.raise_for_status()
        print(result.content)

        records, _ = db.get_approvals(run_id=run.run_id, approval_type="audit")
        for record in records:
            print(title, record["status"])
