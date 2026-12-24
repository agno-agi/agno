"""Ask a workspace provider how Agno handles project files."""

import asyncio
from pathlib import Path

from agno.agent import Agent
from agno.context.workspace import WorkspaceContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    project = WorkspaceContextProvider(
        id="agno",
        name="Agno Project",
        root=Path(__file__).resolve().parents[2],
        model=OpenAIResponses(id="gpt-6.1-terra"),
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=project.get_tools(),
        instructions=project.instructions(),
    )
    await agent.aprint_response(
        "Find the WorkspaceContextProvider and Workspace implementations. "
        "Which files are excluded when I search a project? Cite the source files.",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
