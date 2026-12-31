"""Find and summarize the most recently edited Google Doc."""

import asyncio

from agno.agent import Agent
from agno.models.openai import OpenAIResponses


async def main() -> None:
    from agno.context.gdrive import GoogleDriveContextProvider

    drive = GoogleDriveContextProvider(model=OpenAIResponses(id="gpt-6.1-terra"))
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=drive.get_tools(),
        instructions=drive.instructions(),
    )
    await agent.aprint_response(
        "Find the Google Doc most recently modified in my Drive. "
        "Read it, summarize it in three bullets and cite its webViewLink.",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
