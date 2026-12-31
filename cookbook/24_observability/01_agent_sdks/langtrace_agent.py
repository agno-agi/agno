"""Trace the model and stock lookup calls with Langtrace."""

if __name__ == "__main__":
    from langtrace_python_sdk import langtrace

    langtrace.init()

    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="""\
Look up the current quote for each requested stock.
Include the ticker and report any missing prices.
""",
    )

    agent.print_response("What is the current price of Tesla?")
