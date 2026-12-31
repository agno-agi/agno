"""Write a deployment runbook to a temporary wiki and ask for its rollback step."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.wiki import FileSystemBackend, WikiContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        wiki = WikiContextProvider(
            backend=FileSystemBackend(path=root),
            model=OpenAIResponses(id="gpt-6.1-terra"),
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=wiki.get_tools(),
            instructions=wiki.instructions(),
        )

        await agent.aprint_response(
            "Use update_wiki to write runbooks/deploys.md. After CI passes, "
            "deploy to staging, check error rates, then promote to production. "
            "If error rates spike, restore the previous image.",
            stream=True,
        )
        page = root / "runbooks/deploys.md"
        if not page.is_file():
            raise SystemExit(
                "The runbook was not created. Check the update_wiki response."
            )

        print(page.read_text(encoding="utf-8"))
        await agent.aprint_response(
            "Ask query_wiki how to roll back a failed deployment. Cite the file.",
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
