"""Use Qwen and Yahoo Finance to summarize the latest data for a stock."""

from os import getenv

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.ollama import Ollama
    from agno.tools.yfinance import YFinanceTools

    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    agent = Agent(
        model=Ollama(host="http://localhost:11434", id="qwen3:8b"),
        tools=[YFinanceTools(enable_stock_fundamentals=True)],
        instructions="""\
Look up the current quote and fundamentals using Yahoo Finance.
Show both in a table and flag any missing values. Quotes may be delayed.
""",
    )
    agent.print_response("What are the latest NVDA price and market cap?", stream=True)
