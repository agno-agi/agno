"""Maintain a live task list from creation and status events."""

from agno.agent import Agent
from agno.run.team import (
    RunErrorEvent,
    TaskCreatedEvent,
    TaskStateUpdatedEvent,
    TaskUpdatedEvent,
)
from agno.team import Team, TeamMode

researcher = Agent(
    name="Researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="Extract important details from the workshop notes.",
)
writer = Agent(
    name="Writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Write an invitation using those details.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[researcher, writer],
    max_iterations=6,
    instructions="""\
Create and execute three tasks in order. Ask Researcher to extract the facts.
Give those facts to Writer to draft an invitation, then ask Researcher to check the draft.
Make each new task after the preceding task finishes and include its result.
Mark the goal complete only after all three results arrive. Return the invitation.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    tasks: dict[str, str] = {}
    for event in team.run(
        "Invite families to a free robotics workshop this Saturday at 10 am in Room "
        "B. There are 12 places.",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, (TaskCreatedEvent, TaskUpdatedEvent)):
            tasks[event.task_id] = f"{event.title} ({event.assignee}) [{event.status}]"
            print("\nTask list")
            for task_id, row in tasks.items():
                print(task_id, row)
        elif isinstance(event, TaskStateUpdatedEvent):
            finished = sum(task.status == "completed" for task in event.tasks)
            print(f"Completed {finished} of {len(event.tasks)} tasks")
            if event.completion_summary:
                print(event.completion_summary)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
