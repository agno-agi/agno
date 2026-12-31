"""Trace a structured stock quote in a Phoenix cloud project."""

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

    tracer_provider = register(
        project_name="default",
        auto_instrument=True,
    )

    class StockPrice(BaseModel):
        stock_price: float

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        db=InMemoryDb(),
        instructions="""\
Use the market data tool to look up the requested stock.
Return the reported price in US dollars.
""",
        session_id="test_123",
        output_schema=StockPrice,
    )

    asyncio.run(
        agent.aprint_response("What is the current price of Tesla?", stream=True)
    )
