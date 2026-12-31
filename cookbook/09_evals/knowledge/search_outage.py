"""List offline with --list. Run against a published documentation index with DB_URL set."""

import os

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.eval import Case, EvalSuite, cli
from agno.knowledge import DocsKnowledge
from agno.knowledge.page import SearchUnavailable
from agno.models.openai import OpenAIResponses
from agno.scorer import ToolCallScorer

docs = DocsKnowledge(
    url=os.getenv("DOCS_URL", "https://docs.agno.com"),
    db=PostgresDb(
        db_url=os.getenv("DB_URL", "postgresql+psycopg://ai:ai@localhost:5432/ai")
    ),
)
assistant = Agent(
    model=OpenAIResponses(id="gpt-6.1-terra"),
    context=docs.context(),
    tools=[docs.search_tool(), docs.filesystem.tool()],
    instructions="""Answer from the published guides. If search is unavailable,
    use query_pages to find and read the relevant Markdown before answering.""",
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

if __name__ == "__main__":
    raise SystemExit(cli([suite]))
