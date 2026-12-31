"""
Tool Progress
=============

An async tool reports its progress while it runs with ``report_tool_progress``. The run streams each
report as a ``ToolCallUpdated`` event, and the tool call keeps the last one as ``tool.progress``.
"""

import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run.agent import RunOutput, ToolCallCompletedEvent, ToolCallUpdatedEvent
from agno.tools import report_tool_progress

# ---------------------------------------------------------------------------
# Create Tool
# ---------------------------------------------------------------------------


async def resize_images(count: int) -> str:
    """Resize the user's images to thumbnails.

    Args:
        count: How many images to resize.
    """
    for done in range(count):
        # Status, a message for the person, and any data a UI can use
        report_tool_progress(
            status="working",
            message=f"Resizing image {done + 1} of {count}",
            data={"done": done, "total": count},
        )
        await asyncio.sleep(1)
    return f"Resized {count} images to 200x200 thumbnails."


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[resize_images],
    instructions="Use resize_images when the user asks to resize images.",
)


async def run_agent() -> None:
    async for event in agent.arun(
        "Resize my 3 images.", stream=True, stream_events=True, yield_run_output=True
    ):
        if isinstance(event, ToolCallUpdatedEvent) and event.tool.progress:
            print(f"Progress: {event.tool.progress['message']}")
        elif isinstance(event, ToolCallCompletedEvent):
            print(f"Done: {event.tool.result}")
        elif isinstance(event, RunOutput):
            # The run's tool call keeps the last progress it reported
            print(f"Last progress: {event.tools[0].progress}")
            print(event.content)


# ---------------------------------------------------------------------------
# Run Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    asyncio.run(run_agent())
