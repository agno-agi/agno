"""Send web research spans to Langfuse through OpenLIT."""

if __name__ == "__main__":
    import base64
    import os

    from agno.agent import Agent
    from agno.tools.websearch import WebSearchTools
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
        OTLPSpanExporter,
    )
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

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
    trace_provider = TracerProvider()
    trace_provider.add_span_processor(SimpleSpanProcessor(exporter))

    # Sets the global default tracer provider
    from opentelemetry import trace

    trace.set_tracer_provider(trace_provider)

    import openlit

    # Reuse the global provider and send only traces to Langfuse.
    openlit.init(disable_batch=True, disable_metrics=True, disable_events=True)

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
    )

    agent.print_response("Find a recent space mission update and link the source.")
