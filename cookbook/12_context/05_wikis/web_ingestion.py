"""Let the wiki writer fetch a public PEP, then answer from the saved page."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.web import ExaMCPBackend
from agno.context.wiki import FileSystemBackend, WikiContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        wiki = WikiContextProvider(
            backend=FileSystemBackend(path=root),
            web=ExaMCPBackend(),
            model=OpenAIResponses(id="gpt-6.1-terra"),
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=wiki.get_tools(),
            instructions=wiki.instructions(),
        )

        # Open and close the MCP session in the same task.
        try:
            await wiki.asetup()
            await agent.aprint_response(
                "Use update_wiki to fetch https://peps.python.org/pep-0602/ "
                "and summarize the CPython release cycle in papers/cpython-release-cycle.md. "
                "Cite the source URL. If the fetch fails, leave the wiki empty.",
                stream=True,
            )
            page = root / "papers/cpython-release-cycle.md"
            if not page.is_file():
                raise SystemExit(
                    "No page saved. Check the web fetch and update_wiki response."
                )

            print(page.read_text(encoding="utf-8"))
            # Only the writer has web tools. The reader searches local files.
            await agent.aprint_response(
                "Use query_wiki to find how often CPython releases a new version. Cite the page.",
                stream=True,
            )
        finally:
            await wiki.aclose()


if __name__ == "__main__":
    asyncio.run(main())
