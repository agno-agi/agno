"""Publish a sample call summary to an empty Notion database and look up its deadline."""

import argparse
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.wiki import NotionDatabaseBackend, WikiContextProvider
from agno.context.wiki.notion_ops import parse_page_file
from agno.models.openai import OpenAIResponses


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--publish", action="store_true", help="Create a real Notion page."
    )
    args = parser.parse_args()
    database_id = os.getenv("NOTION_DATABASE_ID")
    token = os.getenv("NOTION_API_KEY")
    if not args.publish or not database_id or not token:
        print(
            "Set NOTION_DATABASE_ID and NOTION_API_KEY, then run with --publish to write to an empty demo database."
        )
        return

    with TemporaryDirectory(dir=os.getenv("WIKI_LOCAL_PATH") or None) as directory:
        backend = NotionDatabaseBackend(
            database_id=database_id,
            token=token,
            local_path=directory,
        )
        wiki = WikiContextProvider(
            backend=backend, model=OpenAIResponses(id="gpt-6.1-terra")
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=wiki.get_tools(),
            instructions=wiki.instructions(),
        )

        try:
            await wiki.sync()
            root = Path(directory)
            if any(root.glob("*.md")):
                print(
                    "Choose an empty Notion database to avoid editing existing pages."
                )
                return

            # The Notion mirror maps each top-level Markdown file to one page.
            await agent.aprint_response(
                "Use update_wiki to write acme-corp.md at the wiki root. "
                "Acme Corp needs SSO by Q3. Their next step is a technical review.",
                stream=True,
            )
            await agent.aprint_response(
                "Use query_wiki to find Acme Corp's SSO deadline. Cite the page.",
                stream=True,
            )

            page = root / "acme-corp.md"
            if page.exists():
                metadata, _ = parse_page_file(page.read_text(encoding="utf-8"))
                if metadata.notion_page_id:
                    page_id = metadata.notion_page_id.replace("-", "")
                    print(f"Open the page at https://www.notion.so/{page_id}")
                    return
            print("Could not confirm a Notion page for acme-corp.md.")
        finally:
            await wiki.aclose()


if __name__ == "__main__":
    asyncio.run(main())
