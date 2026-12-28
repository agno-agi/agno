"""List offline with --list. Run against a published documentation index with DB_URL set."""

import os
import sys

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.eval import Case, EvalSuite, cli
from agno.knowledge import DocsKnowledge
from agno.knowledge.page import SearchUnavailable
from agno.scorer import ToolCallScorer


def main():
    # Discovery needs the case definitions but never searches the index.
    docs = None
    if "--list" not in sys.argv:
        if not os.getenv("DB_URL"):
            raise SystemExit(
                "Set DB_URL to a database with published pages or use --list."
            )
        docs = DocsKnowledge(
            url=os.getenv("DOCS_URL", "https://docs.agno.com"),
            db=PostgresDb(db_url=os.environ["DB_URL"]),
        )

    assistant = Agent(
        model="openai:gpt-6.1-terra",
        context=docs.context() if docs else None,
        tools=[docs.search_tool(), docs.filesystem.tool()] if docs else [],
        instructions="""\
Answer from the published guides.
If search is unavailable, use query_pages to find and read the relevant Markdown before answering.
""",
    )
    suite = EvalSuite(
        id="guides",
        agent=assistant,
        scorers=[ToolCallScorer(expected_tools=["query_pages"])],
        cases=[
            Case(
                "search-down",
                "How can I limit tool calls?",
                mock_search=SearchUnavailable(),
            )
        ],
    )

    return cli([suite])


if __name__ == "__main__":
    raise SystemExit(main())
