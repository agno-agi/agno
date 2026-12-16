"""
Steer Run Now
=============================

Stop what an agent is doing and give it a new message.

A steer waits for the tool batch the run is in. Sent with interrupt=True, it
does not wait: the run cancels the tool calls still running, tells the model
which calls were interrupted, and answers the new message. A call that already
finished keeps its result. A tool that must never be cut off sets
interruptible=False.

Only an async run can be stopped this way. In a sync run the message is taken
in after the tool batch, like any steer.
"""

import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunEvent

RUN_ID = "research-run-2"


async def research_topic(topic: str) -> str:
    """Research a topic and return notes on it. Takes about a minute."""
    try:
        await asyncio.sleep(60)
    except asyncio.CancelledError:
        print(f"[TOOL] research_topic({topic!r}) was cancelled")
        raise
    return f"Notes on {topic}: three recent sources found."


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
agent = Agent(
    name="Research Agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[research_topic],
    instructions=[
        "Research each topic you are asked about with research_topic, one call per topic.",
        "Then write a report with a section per topic.",
    ],
)


async def steer_after(delay_seconds: float) -> None:
    """Stop the research while it is running."""
    await asyncio.sleep(delay_seconds)
    steer = await agent.asteer_run(
        RUN_ID,
        "Stop the research. Tell me in one line what you had found so far.",
        interrupt=True,
    )
    print(f"[STEER] Sent with interrupt=True (id {steer.id})")


async def main() -> None:
    steering = asyncio.create_task(steer_after(5))
    async for event in agent.arun(
        "Research solar power and wind power.",
        run_id=RUN_ID,
        stream=True,
        stream_events=True,
    ):
        if event.event == RunEvent.tool_call_started:
            print(f"[TOOL] {event.tool.tool_name}({event.tool.tool_args})")
        elif event.event == RunEvent.run_steered:
            print(f"[STEERED] The run stopped and took in: {event.content}")
        elif event.event == RunEvent.run_content and event.content:
            print(event.content, end="", flush=True)
    await steering
    print()


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    asyncio.run(main())
