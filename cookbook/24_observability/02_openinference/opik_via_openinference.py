"""Attach a demo session and development metadata to an Opik trace."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools
    from openinference.instrumentation import using_attributes
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry import trace as trace_api
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    # Configure OpenTelemetry to export spans to Opik
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter()))
    trace_api.set_tracer_provider(tracer_provider)

    # Enable automatic instrumentation for Agno
    AgnoInstrumentor().instrument()

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="""\
Check the stock price using the market data tool.
Keep the update short and cite the source.
""",
    )

    with using_attributes(
        session_id="demo-session-001", metadata={"environment": "development"}
    ):
        agent.print_response(
            "What is the current price of Apple and how did it move today?"
        )
