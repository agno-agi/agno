"""
Create the Showcase Agents
==========================

Use the showcase database to create a documentation assistant with pgvector
and a researcher with web and finance tools.

Prerequisites: Postgres on port 5532, OPENAI_API_KEY, ANTHROPIC_API_KEY, and OS_SECURITY_KEY
Run: .venvs/demo/bin/python -m cookbook.05_agent_os.24_showcase.demo
Try: ask Agno Assist about AgentOS, or ask Sage for sourced market context
"""

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.models.anthropic import Claude
from agno.tools.websearch import WebSearchTools
from agno.tools.yfinance import YFinanceTools
from agno.vectordb.pgvector import PgVector

AGNO_DOCS_URL = "https://docs.agno.com/agent-os/introduction.md"


def create_agents(showcase_db: PostgresDb) -> tuple[Agent, Agent, Knowledge]:
    """Open the vector index when the showcase starts."""
    agno_docs = Knowledge(
        name="Agno Documentation",
        description="Agno documentation used by the showcase RAG assistant.",
        content_db=showcase_db,
        vector_db=PgVector(
            db=showcase_db,
            table_name="agent_os_showcase_documents",
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
        max_results=5,
    )

    agno_assist = Agent(
        id="agno-assist",
        name="Agno Assist",
        role="Answer questions about Agno from the indexed documentation.",
        model="openai:gpt-6.1-terra",
        db=showcase_db,
        knowledge=agno_docs,
        instructions="""Search the Agno documentation before answering.
Base framework claims on retrieved documentation.
Say when the indexed documentation does not answer the question.
Keep answers concise and include the relevant documentation URL.""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    sage = Agent(
        id="sage",
        name="Sage",
        role="Research current market questions with web and financial data.",
        model=Claude(id="claude-sonnet-4-6"),
        db=showcase_db,
        tools=[
            WebSearchTools(
                enable_search=True,
                enable_news=True,
                fixed_max_results=5,
                timeout=20,
            ),
            YFinanceTools(
                enable_stock_price=True,
                enable_company_info=True,
                enable_stock_fundamentals=True,
                enable_analyst_recommendations=True,
                enable_company_news=True,
            ),
        ],
        instructions="""Use YFinanceTools for prices, fundamentals, and analyst data.
Use WebSearchTools for current context and claims outside market data.
Cite web sources and label market data with its retrieval date.
Separate observed facts from your interpretation.
Never claim to have used a tool unless its result is in the run.""",
        add_history_to_context=True,
        num_history_runs=3,
        add_datetime_to_context=True,
    )
    return agno_assist, sage, agno_docs
