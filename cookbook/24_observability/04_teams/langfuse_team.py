"""Compare synchronous and asynchronous financial analysis in Langfuse."""

if __name__ == "__main__":
    import asyncio
    import base64
    import os
    from argparse import ArgumentParser
    from uuid import uuid4

    from agno.agent import Agent
    from agno.team import Team
    from agno.tools.websearch import WebSearchTools
    from agno.tools.yfinance import YFinanceTools
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--async",
        dest="use_async",
        action="store_true",
        help="Stream the team response asynchronously.",
    )
    args = parser.parse_args()

    credentials = (
        f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}"
    )
    token = base64.b64encode(credentials.encode()).decode()
    exporter = OTLPSpanExporter(
        endpoint="https://us.cloud.langfuse.com/api/public/otel/v1/traces",
        headers={
            "Authorization": f"Basic {token}",
            "x-langfuse-ingestion-version": "4",
        },
    )
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))

    AgnoInstrumentor().instrument(tracer_provider=tracer_provider)

    # First agent for market data
    market_data_agent = Agent(
        name="Market Data Agent",
        role="Fetch and analyze stock market data",
        id="market-data",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="""\
You are a market data specialist.
Focus on current stock prices and key metrics.
Always present data in tables.
""",
    )

    # Second agent for news and research
    news_agent = Agent(
        name="News Research Agent",
        role="Research company news",
        id="news-research",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
        instructions="""\
You are a financial news analyst.
Focus on recent company news and developments.
Always cite your sources.
""",
    )

    # Create team with both agents
    financial_team = Team(
        name="Financial Analysis Team",
        id=str(uuid4()),
        user_id=str(uuid4()),
        model="openai:gpt-6.1-terra",
        members=[
            market_data_agent,
            news_agent,
        ],
        instructions="""\
Coordinate between market data and news analysis.
First get market data, then relevant news.
Combine the information into a clear summary.
""",
        show_members_responses=True,
    )

    question = (
        "Analyze Tesla (TSLA) using its latest stock price and recent company news."
    )
    if args.use_async:
        asyncio.run(financial_team.aprint_response(question, stream=True))
    else:
        financial_team.print_response(question, stream=True)
