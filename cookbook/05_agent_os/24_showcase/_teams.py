"""
Create the Showcase Finance Team
================================

Combine Sage's current research with a focused market-data specialist. The
Team delegates both perspectives and returns one sourced finance brief.

Prerequisites: Postgres on port 5532, OPENAI_API_KEY, ANTHROPIC_API_KEY, and OS_SECURITY_KEY
Run: .venvs/demo/bin/python -m cookbook.05_agent_os.24_showcase.demo
Try: ask the Finance Team to compare a company's news with its fundamentals
"""

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.team import Team
from agno.tools.yfinance import YFinanceTools


def create_finance_team(sage: Agent, showcase_db: PostgresDb) -> Team:
    """Reuse the standalone researcher and database in the team."""
    market_analyst = Agent(
        id="market-analyst",
        name="Market Analyst",
        role="Retrieve and interpret company fundamentals and price data.",
        model="openai:gpt-6.1-terra",
        db=showcase_db,
        tools=[
            YFinanceTools(
                enable_stock_price=True,
                enable_company_info=True,
                enable_stock_fundamentals=True,
                enable_income_statements=True,
                enable_key_financial_ratios=True,
                enable_analyst_recommendations=True,
            )
        ],
        instructions="""Use the financial tools before stating prices or fundamentals.
State the ticker and currency for every company.
Use a compact table when comparing metrics.
Do not present the analysis as investment advice.""",
    )

    return Team(
        id="finance-team",
        name="Finance Team",
        description="Current research and market data combined in one finance brief.",
        model="openai:gpt-6.1-terra",
        db=showcase_db,
        members=[sage, market_analyst],
        instructions="""Delegate current news and broad context to Sage.
Delegate exact market and fundamentals work to the Market Analyst.
Reconcile the two member responses into one concise, sourced brief.
Distinguish facts, interpretation, and material uncertainty.
Do not present the response as investment advice.""",
        delegate_to_all_members=True,
        show_members_responses=True,
    )
