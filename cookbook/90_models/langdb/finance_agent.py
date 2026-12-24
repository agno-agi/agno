"""Use LangDB and Yahoo Finance to summarize a company's fundamentals."""

from os import environ

from agno.agent import Agent
from agno.models.langdb import LangDB

if __name__ == "__main__":
    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        model=LangDB(id=environ["LANGDB_MODEL_ID"]),
        tools=[YFinanceTools(enable_stock_price=False, enable_stock_fundamentals=True)],
        instructions="""\
Use the fundamentals tool to look up the requested ticker.
Show the company, sector, market cap and earnings per share in a table.
Mark missing values as unavailable.
""",
    )

    agent.print_response("Summarize fundamentals for TSLA", stream=True)
