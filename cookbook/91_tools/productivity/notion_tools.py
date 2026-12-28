"""Find travel notes in Notion, with an optional sample page for a demo database."""

import argparse
import json
from os import environ

from agno.agent import Agent


def add_sample() -> None:
    from agno.tools.notion import NotionTools
    from notion_client import Client

    # Match the single-source database API used by the search tool.
    writer = NotionTools(enable_search_pages=False)
    with Client(auth=environ["NOTION_API_KEY"], notion_version="2022-06-28") as client:
        writer.client = client
        page = json.loads(
            writer.create_page(
                title="Ha Giang Loop",
                tag="travel",
                content="Plan a four-day trip through northern Vietnam.",
            )
        )
        if not page["success"]:
            raise RuntimeError(page["error"])
        print("Created", page["url"])

        # Append only to the page created by this run.
        update = json.loads(
            writer.update_page(
                page_id=page["page_id"], content="Include Ma Pi Leng Pass."
            )
        )
        if not update["success"]:
            raise RuntimeError(update["error"])
        print("Added the mountain pass to the itinerary.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--add-sample",
        action="store_true",
        help="Create a new travel page and append one paragraph before searching.",
    )
    args = parser.parse_args()
    from agno.tools.notion import NotionTools

    if args.add_sample:
        add_sample()

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[NotionTools(enable_create_page=False, enable_update_page=False)],
        instructions="""\
Search once by tag. List the returned titles and URLs.
Report empty results or errors, and never infer the contents from a title.
""",
        tool_call_limit=1,
    )
    agent.print_response("List the pages tagged travel.", stream=True)
