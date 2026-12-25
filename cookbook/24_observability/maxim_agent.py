"""Trace a stock price lookup from the model request through the tool call."""

from os import getenv

if __name__ == "__main__":
    keys = ("MAXIM_API_KEY", "MAXIM_LOG_REPO_ID", "OPENAI_API_KEY")
    if not all(getenv(key) for key in keys):
        raise SystemExit("Set MAXIM_API_KEY, MAXIM_LOG_REPO_ID and OPENAI_API_KEY.")

    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools
    from maxim import Maxim
    from maxim.logger.agno import instrument_agno

    instrument_agno(Maxim().logger())

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="""\
Use the stock price tool for the requested symbol.
If the price is unavailable, say so instead of estimating it.
""",
    )
    response = agent.run("What price does Yahoo Finance report for Tesla (TSLA)?")
    response.raise_for_status()
    print("Tools called:", [call.tool_name for call in response.tools or []])
    print(response.content)
