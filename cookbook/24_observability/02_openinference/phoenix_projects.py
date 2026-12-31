"""Route the quote and search traces to two different Phoenix projects."""

import asyncio


async def main() -> None:
    import os

    from agno.agent import Agent
    from agno.db.in_memory import InMemoryDb
    from agno.tools.websearch import WebSearchTools
    from agno.tools.yfinance import YFinanceTools
    from openinference.instrumentation import dangerously_using_project
    from phoenix.otel import register
    from pydantic import BaseModel

    if not os.getenv("PHOENIX_API_KEY"):
        raise ValueError("Set PHOENIX_API_KEY before starting the Phoenix exporter.")
    if not os.getenv("PHOENIX_COLLECTOR_ENDPOINT"):
        raise ValueError(
            "Set PHOENIX_COLLECTOR_ENDPOINT to your Phoenix organization URL."
        )

    # Register a single tracer provider (project name here is the default)
    register(
        project_name="default",
        auto_instrument=True,
    )

    class StockPrice(BaseModel):
        stock_price: float

    class SearchResult(BaseModel):
        summary: str
        sources: list[str]

    # Agent 1 - Stock Price Agent
    stock_agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        db=InMemoryDb(),
        instructions="""\
Use the market data tool to look up the requested stock.
Return the reported price in US dollars.
""",
        session_id="stock_session",
        output_schema=StockPrice,
    )

    # Agent 2 - Search Agent
    search_agent = Agent(
        name="Search Agent",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        db=InMemoryDb(),
        instructions="""\
Search the web for recent coverage.
Summarize the findings and include links to your sources.
""",
        session_id="search_session",
        output_schema=SearchResult,
    )

    # Run stock_agent and send traces to "default" project
    with dangerously_using_project("default"):
        await stock_agent.aprint_response(
            "What is the current price of Tesla?", stream=True
        )

    # Run search_agent and send traces to "Testing-agno" project
    with dangerously_using_project("Testing-agno"):
        await search_agent.aprint_response(
            "What is the latest news about AI?", stream=True
        )


if __name__ == "__main__":
    asyncio.run(main())
