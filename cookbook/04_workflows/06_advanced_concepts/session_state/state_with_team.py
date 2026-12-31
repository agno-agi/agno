"""Hand off project tasks from a team's tools to a second agent in the same session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.run import RunContext
from agno.team import Team
from agno.workflow import Step, Workflow


def add_task(run_context: RunContext, task: str, owner: str) -> str:
    """Create a task assigned to the specified owner."""
    tasks = run_context.session_state["tasks"]
    tasks[task] = {"owner": owner, "status": "pending"}
    return f"Created {task} for {owner}"


def delete_task(run_context: RunContext, task: str) -> str:
    """Remove a task if requested."""
    removed = run_context.session_state["tasks"].pop(task, None)
    return f"Removed {task}" if removed else f"Missing task: {task}"


def update_task(run_context: RunContext, task: str, owner: str, status: str) -> str:
    """Update the owner and status of an existing task."""
    tasks = run_context.session_state["tasks"]
    if task not in tasks:
        return f"Missing task: {task}"
    tasks[task].update(owner=owner, status=status)
    return f"{task}: {status} ({owner})"


if __name__ == "__main__":
    coordinator = Agent(
        name="Coordinator",
        model="openai:gpt-6.1-terra",
        role="Suggest owners when the request omits an owner.",
    )
    team = Team(
        name="Project desk",
        model="openai:gpt-6.1-terra",
        members=[coordinator],
        tools=[add_task, delete_task],
        instructions="""\
Use your tools to create or delete tasks only when requested.
Consult the coordinator for missing owners.
Pass along any request to update the owner or status verbatim.
""",
    )
    manager = Agent(
        model="openai:gpt-6.1-terra",
        tools=[update_task],
        instructions="""\
Call update_task only for explicit owner or status updates.
Otherwise repeat the project desk's confirmation.
""",
    )
    workflow = Workflow(
        name="Project tracker",
        db=InMemoryDb(),
        session_id="launch",
        session_state={"tasks": {}},
        steps=[Step(name="Triage", team=team), Step(name="Update", agent=manager)],
    )

    for request in [
        "Create the task Proofread for Kai.",
        "Update Proofread to owner Sam and status complete.",
        "Delete the task Proofread.",
    ]:
        print(request)
        workflow.run(request)
        print("Tasks:", workflow.get_session_state()["tasks"])
