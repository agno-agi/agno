"""
Langtrace Integration
=====================

Demonstrates instrumenting an Agno agent with Langtrace.
"""

if __name__ == "__main__":
    from langtrace_python_sdk import langtrace

    langtrace.init()

    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="You are a stock price agent. Answer questions in the style of a stock analyst.",
    )

    agent.print_response("What is the current price of Tesla?")
