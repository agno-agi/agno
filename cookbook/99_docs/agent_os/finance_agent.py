"""Serve one market data agent through both A2A and AG-UI on port 7777."""

import uvicorn
from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI
    from agno.tools.yfinance import YFinanceTools

    analyst = Agent(
        id="market-analyst",
        name="Market Analyst",
        model="openai:gpt-6.1-terra",
        db=InMemoryDb(),
        tools=[
            YFinanceTools(
                enable_stock_price=True,
                enable_company_info=True,
                enable_stock_fundamentals=True,
                enable_analyst_recommendations=True,
            )
        ],
        instructions="""\
Use the finance tools for the requested ticker symbols.
Present the requested figures in a compact table and mark missing data as unavailable.
Attribute analyst ratings to their source and avoid giving investment advice.
""",
    )

    agent_os = AgentOS(
        agents=[analyst],
        a2a_interface=True,
        interfaces=[AGUI(agent=analyst)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
