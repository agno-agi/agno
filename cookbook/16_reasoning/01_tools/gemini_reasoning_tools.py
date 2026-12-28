"""Use reasoning tools with Gemini Pro to check market data."""

from agno.agent import Agent
from agno.models.google import Gemini
from agno.tools.reasoning import ReasoningTools
from agno.tools.yfinance import YFinanceTools

instructions = """\
Use think to pick a comparison period. Use analyze to check both quotes cover that period.
Label the date and source of the data and flag missing values.
"""

if __name__ == "__main__":
    agent = Agent(
        model=Gemini(id="gemini-2.5-pro"),
        tools=[
            ReasoningTools(add_instructions=True),
            YFinanceTools(enable_company_info=True, enable_historical_prices=True),
        ],
        instructions=instructions,
    )
    agent.print_response(
        "Compare NVDA and TSLA using dated sources. Show the figures in a table and "
        "flag any missing data.",
        stream=True,
    )
