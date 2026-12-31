"""Read an Office document in Google Drive."""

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
        "Find a .docx, .xlsx or .pptx file in my Drive. Read it and "
        "summarize its contents. Include the file name and link.",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
