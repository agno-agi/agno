"""
Arize Phoenix Via OpenInference
===============================

Demonstrates instrumenting an Agno agent with OpenInference and sending traces to Phoenix.
"""

if __name__ == "__main__":
    import asyncio
    import os

    from agno.agent import Agent
    from agno.db.in_memory import InMemoryDb
    from agno.tools.yfinance import YFinanceTools
    from phoenix.otel import register
    from pydantic import BaseModel

    if not os.getenv("PHOENIX_API_KEY"):
        raise ValueError("Set PHOENIX_API_KEY before starting the Phoenix exporter.")
    if not os.getenv("PHOENIX_COLLECTOR_ENDPOINT"):
        raise ValueError(
            "Set PHOENIX_COLLECTOR_ENDPOINT to your Phoenix organization URL."
        )

    # Configure the Phoenix tracer
    tracer_provider = register(
        project_name="default",  # Default is 'default'
        auto_instrument=True,  # Automatically use the installed OpenInference instrumentation
    )

    class StockPrice(BaseModel):
        stock_price: float

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        db=InMemoryDb(),
        instructions="You are a stock price agent. Answer questions in the style of a stock analyst.",
        session_id="test_123",
        output_schema=StockPrice,
    )

    asyncio.run(
        agent.aprint_response("What is the current price of Tesla?", stream=True)
    )
