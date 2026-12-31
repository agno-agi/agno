"""Trace task iterations, tool calls and the leader's streamed text."""

from agno.agent import Agent
from agno.run.team import (
    RunContentEvent,
    RunErrorEvent,
    TaskIterationCompletedEvent,
    TaskIterationStartedEvent,
    TaskStateUpdatedEvent,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
)
from agno.team import Team, TeamMode

researcher = Agent(
    name="Researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="Identify one benefit and one drawback of splitting a service.",
)
summarizer = Agent(
    name="Summarizer",
    id="summarizer",
    model="openai:gpt-6.1-terra",
    role="Condense the findings into a two-sentence tradeoff.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[researcher, summarizer],
    max_iterations=6,
    instructions="""\
Create and execute a research task.
Give Summarizer those findings in a new task and execute it.
Mark the goal complete only when both tasks have results. Return the summary.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    for event in team.run(
        "Should we move email notifications into a separate service?",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, TaskIterationStartedEvent):
            print(f"Iteration {event.iteration} of {event.max_iterations}")
        elif (
            isinstance(event, (ToolCallStartedEvent, ToolCallCompletedEvent))
            and event.tool
        ):
            print(f"{event.event} {event.tool.tool_name}")
        elif isinstance(event, TaskIterationCompletedEvent):
            print(f"Iteration {event.iteration} finished")
        elif isinstance(event, TaskStateUpdatedEvent):
            print(
                f"\nTasks recorded {len(event.tasks)}, goal marked complete {event.goal_complete}"
            )
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
    print()
