"""Use Qwen and Yahoo Finance to summarize the latest data for a stock."""

from agno.agent import Agent
from agno.models.ollama import Ollama
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    agent = Agent(
        model=Ollama(id="qwen3:8b"),
        tools=[YFinanceTools()],
        instructions="Use a table to display the market data.",
    )
    agent.print_response("Write a short report on NVDA.", stream=True)
