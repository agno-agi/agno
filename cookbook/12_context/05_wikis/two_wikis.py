"""Draft a launch post using a writable product wiki and a read-only voice guide."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.wiki import FileSystemBackend, WikiContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    with TemporaryDirectory() as directory:
        knowledge_dir = Path(directory) / "knowledge"
        voice_dir = Path(directory) / "voice"
        knowledge_dir.mkdir()
        voice_dir.mkdir()
        (knowledge_dir / "launch.md").write_text(
            "# Wiki search\n\nTeams can now ask questions about Markdown runbooks "
            "and see the source file alongside each answer.\n",
            encoding="utf-8",
        )
        (voice_dir / "linkedin.md").write_text(
            "# LinkedIn\n\nStart with a question. Give one concrete example. "
            "Use at most three sentences and no hashtags.\n",
            encoding="utf-8",
        )

        knowledge = WikiContextProvider(
            id="company_knowledge",
            backend=FileSystemBackend(path=knowledge_dir),
            model=OpenAIResponses(id="gpt-6.1-terra"),
        )
        voice = WikiContextProvider(
            id="company_voice",
            backend=FileSystemBackend(path=voice_dir),
            model=OpenAIResponses(id="gpt-6.1-terra"),
            write=False,
        )
        tools = [*knowledge.get_tools(), *voice.get_tools()]
        print("Available tools", ", ".join(tool.name for tool in tools))

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=tools,
            instructions=f"""\
{knowledge.instructions()}
{voice.instructions()}
Use the product wiki for facts and the voice guide for writing style.
""",
        )
        await agent.aprint_response(
            "Read both wikis and draft a LinkedIn post about our latest launch. "
            "Return the draft here without publishing it.",
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
