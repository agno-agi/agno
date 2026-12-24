"""Use LangDB and Yahoo Finance to summarize a company's fundamentals."""

from agno.agent import Agent
from agno.models.langdb import LangDB
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    agent = Agent(
        model=LangDB(id="llama3-1-70b-instruct-v1.0"),
        tools=[YFinanceTools()],
        instructions="Research the company and show its fundamentals in a table.",
    )

    agent.print_response("Summarize fundamentals for TSLA", stream=True)
