"""Use reasoning tools with Llama to check market data."""

from agno.agent import Agent
from agno.tools.reasoning import ReasoningTools
from agno.tools.yfinance import YFinanceTools

instructions = """\
Use the tools to check each figure before drawing a conclusion.
Label the date and source of the data and flag missing values.
"""

if __name__ == "__main__":
    from agno.models.meta import Llama

    agent = Agent(
        model=Llama(id="Llama-4-Maverick-17B-128E-Instruct-FP8"),
        tools=[
            ReasoningTools(add_instructions=True),
            YFinanceTools(enable_company_info=True),
        ],
        instructions=instructions,
    )
    agent.print_response(
        "Report NVDA's latest price and compare it with its 52-week range.", stream=True
    )
