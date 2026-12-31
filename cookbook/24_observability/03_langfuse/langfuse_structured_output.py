"""Trace the model response and inspect the structured stock quote."""

if __name__ == "__main__":
    import base64
    import os
    from enum import Enum

    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from pydantic import BaseModel, Field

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

    class MarketArea(Enum):
        USA = "USA"
        UK = "UK"
        EU = "EU"
        ASIA = "ASIA"

    class StockPrice(BaseModel):
        price: str = Field(description="The price of the stock")
        symbol: str = Field(description="The symbol of the stock")
        date: str = Field(description="Current day")
        area: MarketArea

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="""\
Use the stock price tool for the requested symbol.
Include the date and market for the quote.
""",
        output_schema=StockPrice,
    )

    agent.print_response("What is the current price of Tesla?")
