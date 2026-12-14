"""
Steer Run
=============================

Send a message to an agent while it is working.

The run takes the message in after the tool batch it is running, as a user
message the next model call sees. Nothing that already ran is thrown away, and
the tool call in flight is not interrupted.

A message sent while the model writes its answer is taken in once the answer
is done, and the model answers again. The RunSteered event tells you a message
arrived; if the run completes without one, send the message as a new run.
"""

import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunEvent

RUN_ID = "research-run-1"


async def research_topic(topic: str) -> str:
    """Research a topic and return notes on it. Takes a few seconds."""
    await asyncio.sleep(5)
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
    """Change the plan while the agent is working."""
    await asyncio.sleep(delay_seconds)
    steer = await agent.asteer_run(
        RUN_ID, "Change of plan: skip the report and reply with a two-line summary."
    )
    print(f"[STEER] Sent while the agent was working (id {steer.id})")


async def main() -> None:
    steering = asyncio.create_task(steer_after(2))
    async for event in agent.arun(
        "Research solar power, then wind power.",
        run_id=RUN_ID,
        stream=True,
        stream_events=True,
    ):
        if event.event == RunEvent.tool_call_started:
            print(f"[TOOL] {event.tool.tool_name}({event.tool.tool_args})")
        elif event.event == RunEvent.run_steered:
            print(f"[STEERED] The run took in: {event.content}")
        elif event.event == RunEvent.run_content and event.content:
            print(event.content, end="", flush=True)
    await steering
    print()


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    asyncio.run(main())
