"""Set high reasoning effort on Grok for a market comparison."""

from agno.agent import Agent
from agno.models.xai import xAI
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    agent = Agent(
        model=xAI(id="grok-3-mini-fast", reasoning_effort="high"),
        tools=[YFinanceTools(enable_company_info=True, enable_historical_prices=True)],
    )
    agent.print_response(
        "Compare NVDA and TSLA using dated sources. Show the figures in a table and "
        "flag any missing data.",
        stream=True,
    )
