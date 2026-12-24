"""Use GPT-5.6 Sol with Yahoo Finance to analyze a stock."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    agent = Agent(model=OpenAIResponses(id="gpt-5.6-sol"), tools=[YFinanceTools()])

    agent.print_response(
        "Summarize NVDA earnings, recent price changes and key risks.", stream=True
    )
