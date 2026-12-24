"""
LangWatch Integration
=====================

Demonstrates instrumenting an Agno agent and sending traces to LangWatch.
"""

if __name__ == "__main__":
    import langwatch
    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools
    from openinference.instrumentation.agno import AgnoInstrumentor

    # Initialize LangWatch and instrument Agno
    langwatch.setup(instrumentors=[AgnoInstrumentor()])

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="You are a stock price agent. Answer questions in the style of a stock analyst.",
    )

    agent.print_response("What is the current price of Tesla?")
