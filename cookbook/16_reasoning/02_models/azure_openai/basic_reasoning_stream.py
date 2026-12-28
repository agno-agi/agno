"""Stream async events from GPT-4.1 on Azure and check for reasoning content."""

import asyncio

from agno.agent import Agent
from agno.models.azure.openai_chat import AzureOpenAI
from agno.run.agent import RunEvent


async def main() -> None:
    # GPT-4.1 writes the answer. Only a native reasoning model can run the first pass.
    agent = Agent(
        model=AzureOpenAI(id="gpt-4.1", azure_deployment="gpt-4.1"),
        reasoning_model=AzureOpenAI(id="gpt-5.2", azure_deployment="gpt-5.2"),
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
