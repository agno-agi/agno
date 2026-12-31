"""Send a stock lookup to a local Phoenix collector."""

if __name__ == "__main__":
    import os

    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools
    from phoenix.otel import register

    if os.getenv("PHOENIX_API_KEY") or os.getenv("PHOENIX_CLIENT_HEADERS"):
        raise ValueError(
            "Use a clean shell without Phoenix cloud credentials for the local collector."
        )
    os.environ["PHOENIX_COLLECTOR_ENDPOINT"] = "http://localhost:6006"

    tracer_provider = register(
        project_name="agno-stock-price-agent",
        auto_instrument=True,
    )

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
