"""Trace a sample order lookup in LangSmith using OpenInference and OTLP HTTP."""

import os


def order_status(order_id: str) -> str:
    """Look up the shipping status of a sample order."""
    return {"A42": "Shipped on Tuesday"}.get(order_id, "Unknown order")


if __name__ == "__main__":
    from agno.agent import Agent
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    base = os.environ["LANGSMITH_ENDPOINT"].rstrip("/")
    if base not in {
        "https://eu.api.smith.langchain.com",
        "https://api.smith.langchain.com",
    }:
        raise ValueError("Set LANGSMITH_ENDPOINT to the EU or US API origin.")
    exporter = OTLPSpanExporter(
        endpoint=f"{base}/otel/v1/traces",
        headers={
            "x-api-key": os.environ["LANGSMITH_API_KEY"],
            "Langsmith-Project": os.environ["LANGSMITH_PROJECT"],
        },
    )
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    try:
        AgnoInstrumentor().instrument(tracer_provider=provider)
        agent = Agent(
            name="Order support",
            model="openai:gpt-6.1-terra",
            tools=[order_status],
        )
        response = agent.run("Use order_status to check order A42. When did it ship?")
        response.raise_for_status()
        print(response.content)
    finally:
        provider.shutdown()
