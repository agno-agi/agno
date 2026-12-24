"""Watch two reviewers work concurrently and stream the team’s recommendation."""

import asyncio
from time import perf_counter

from agno.agent import Agent
from agno.run.agent import RunCompletedEvent, RunStartedEvent
from agno.run.team import RunContentEvent, RunErrorEvent
from agno.team import Team, TeamMode

editor = Agent(
    name="Editor",
    id="editor",
    model="openai:gpt-6.1-terra",
    role="Check whether the invitation gives a clear next step.",
)
coordinator = Agent(
    name="Coordinator",
    id="coordinator",
    model="openai:gpt-6.1-terra",
    role="Check the time, location and equipment details.",
)
team = Team(
    name="Invitation review",
    members=[editor, coordinator],
    mode=TeamMode.broadcast,
    model="openai:gpt-6.1-terra",
    stream_member_events=True,
    instructions="""\
Send the invitation to both reviewers with delegate_task_to_members.
Combine their suggestions in a short checklist for the organizer.
""",
)


async def main() -> None:
    start = perf_counter()
    async for event in team.arun(
        "Review this invitation: Join our photography workshop on Friday at 2 pm. Bring a camera.",
        stream=True,
        stream_events=True,
    ):
        if isinstance(event, (RunStartedEvent, RunCompletedEvent)):
            print(f"{perf_counter() - start:.2f}s {event.agent_name} {event.event}")
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
    print()


if __name__ == "__main__":
    asyncio.run(main())
