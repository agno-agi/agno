"""Extract job applications from notes and save them with a tracker tool."""

from typing import Literal

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.workflow import Step, Workflow
from pydantic import BaseModel


class JobApplication(BaseModel):
    company: str
    role: str
    status: Literal["Applied", "Interview", "Offer", "Rejected", "Withdrawn"]


def save_application(run_context: RunContext, application: JobApplication) -> str:
    """Record a job application or replace its previous status."""
    jobs = run_context.session_state["applications"]
    key = f"{application.role} at {application.company}"
    jobs[key] = application.status
    return f"Recorded {key}"


def list_applications(run_context: RunContext) -> str:
    """List the roles and statuses recorded so far."""
    jobs = run_context.session_state["applications"]
    return "\n".join(f"{role}: {status}" for role, status in jobs.items())


if __name__ == "__main__":
    extractor = Agent(
        model="openai:gpt-6.1-terra",
        output_schema=JobApplication,
        instructions="Extract the company, role and application status from the note.",
    )
    tracker = Agent(
        model="openai:gpt-6.1-terra",
        tools=[save_application, list_applications],
        instructions="""\
Call save_application with the extracted application.
Then call list_applications and display the full list.
""",
    )
    workflow = Workflow(
        name="Application tracker",
        db=InMemoryDb(),
        session_id="job-search",
        session_state={"applications": {}},
        steps=[
            Step(name="Extract", agent=extractor),
            Step(name="Track", agent=tracker),
        ],
    )

    for note in [
        "Applied for the Developer role at Acme.",
        "Interview scheduled for the Designer role at Globex.",
    ]:
        workflow.print_response(note, stream=True)
    print("Saved applications:", workflow.get_session_state()["applications"])
