"""Read the Context cookbook with a filesystem provider."""

import asyncio
from pathlib import Path

from agno.agent import Agent
from agno.context.fs import FilesystemContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    files = FilesystemContextProvider(
        id="cookbooks",
        root=Path(__file__).resolve().parent,
        model=OpenAIResponses(id="gpt-6.1-terra"),
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=files.get_tools(),
        instructions=files.instructions(),
    )
    await agent.aprint_response(
        "Read README.md and 10_custom_provider.py in this folder. "
        "How do I give an agent a new context provider? Cite both files.",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
