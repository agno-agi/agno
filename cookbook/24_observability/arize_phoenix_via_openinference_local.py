"""
Arize Phoenix Local Via OpenInference
=====================================

Demonstrates instrumenting an Agno agent and sending traces to a local Phoenix instance.
"""

if __name__ == "__main__":
    import os

    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools
    from phoenix.otel import register

    os.environ["PHOENIX_COLLECTOR_ENDPOINT"] = "http://localhost:6006"

    # Configure the Phoenix tracer
    tracer_provider = register(
        project_name="agno-stock-price-agent",  # Default is 'default'
        auto_instrument=True,  # Automatically use the installed OpenInference instrumentation
    )

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="You are a stock price agent. Answer questions in the style of a stock analyst.",
    )

    agent.print_response("What is the current price of Tesla?")
