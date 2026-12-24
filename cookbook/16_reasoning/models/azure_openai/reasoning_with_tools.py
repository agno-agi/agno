"""Give an Azure GPT-5.2 deployment access to stock data."""

from agno.agent import Agent
from agno.models.azure.openai_chat import AzureOpenAI
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    agent = Agent(
        model=AzureOpenAI(id="gpt-5.2"),
        tools=[YFinanceTools(enable_company_info=True, enable_historical_prices=True)],
    )
    agent.print_response(
        "Compare NVDA and TSLA using dated sources. Show the figures in a table and "
        "flag any missing data.",
        stream=True,
    )
