"""Compare two stocks with a separate reasoning model and Yahoo Finance."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
        tools=[YFinanceTools(enable_company_info=True, enable_historical_prices=True)],
    )
    agent.print_response(
        "Compare NVDA and TSLA using dated sources. Show the figures in a table and "
        "flag any missing data.",
        stream=True,
    )
