"""Stream async events from Gemini on Vertex AI and check for reasoning content."""

import asyncio

from agno.agent import Agent
from agno.models.google import Gemini
from agno.run.agent import RunEvent


async def main() -> None:
    agent = Agent(
        model=Gemini(
            id="gemini-3.7-flash",
            vertexai=True,
            thinking_level="high",
            include_thoughts=True,
        )
    )
    question = "What is 25 times 37? Include a quick arithmetic check."
    async for event in agent.arun(question, stream=True, stream_events=True):
        if event.event == RunEvent.run_error:
            raise RuntimeError(event.content)
        if event.event == RunEvent.run_cancelled:
            raise RuntimeError(event.reason)
        if event.event == RunEvent.run_content and event.content:
            print(event.content, end="", flush=True)
        if event.event == RunEvent.run_completed:
            print(
                "\nReasoning characters returned:", len(event.reasoning_content or "")
            )
            break
    else:
        raise RuntimeError("The stream ended without a completion event.")


if __name__ == "__main__":
    asyncio.run(main())
