"""Stream two stock quotes and export their spans to Logfire."""

import asyncio


async def main() -> None:
    import os

    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    exporter = OTLPSpanExporter(
        endpoint="https://logfire-eu.pydantic.dev/v1/traces",
        headers={"Authorization": os.environ["LOGFIRE_WRITE_TOKEN"]},
    )
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))

    # Start instrumenting agno
    AgnoInstrumentor().instrument(tracer_provider=tracer_provider)

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="""\
Look up the current quote for each requested stock.
Include the ticker and report any missing prices.
""",
    )

    await agent.aprint_response(
        "What is the current price of Tesla? Then find the current price of NVIDIA",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
