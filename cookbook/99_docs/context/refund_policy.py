"""Ask a filesystem provider for a refund deadline and the file it came from."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.fs import FilesystemContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "refunds.md").write_text(
            "Refund requests are accepted within 30 days of delivery.\n",
            encoding="utf-8",
        )

        fs = FilesystemContextProvider(
            id="docs", root=root, model=OpenAIResponses(id="gpt-5.4-mini")
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=fs.get_tools(),
            instructions=fs.instructions(),
        )
        await agent.aprint_response(
            "Use query_docs to find the refund deadline. Cite the file.", stream=True
        )


if __name__ == "__main__":
    asyncio.run(main())
