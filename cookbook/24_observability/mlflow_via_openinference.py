"""Trace a sample order lookup in MLflow using OpenInference and OTLP HTTP."""

import asyncio
import os


def order_status(order_id: str) -> str:
    """Look up the shipping status of a sample order."""
    return {"A42": "Shipped on Tuesday"}.get(order_id, "Unknown order")


async def main() -> None:
    from agno.agent import Agent
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    base = os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000").rstrip("/")
    exporter = OTLPSpanExporter(
        endpoint=f"{base}/v1/traces",
        headers={"x-mlflow-experiment-id": "0"},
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
        response = await agent.arun(
            "Use order_status to check order A42. When did it ship?"
        )
        response.raise_for_status()
        print(response.content)
    finally:
        provider.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
