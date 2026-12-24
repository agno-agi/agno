"""
Atla Observability Integration
==============================

Demonstrates adding Atla observability to an Agno agent.
"""

if __name__ == "__main__":
    from os import getenv

    from agno.agent import Agent
    from agno.tools.websearch import WebSearchTools
    from atla_insights import configure, instrument_agno

    configure(token=getenv("ATLA_API_KEY"))

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        instructions="You are a stock price agent. Answer questions in the style of a stock analyst.",
    )

    # Instrument and run
    with instrument_agno("openai"):
        agent.print_response("What are the latest news about the stock market?")
