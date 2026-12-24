"""Send Agno spans to MLflow over OTLP HTTP.

Use MLflow 3.6 or later with a SQL-backed tracking store. Install
openinference-instrumentation-agno and opentelemetry-exporter-otlp-proto-http.
Start a local server in a separate terminal.

    mlflow server --backend-store-uri sqlite:///mlflow.db --host 127.0.0.1 --port 5000
"""

import asyncio


async def main() -> None:
    import os

    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")

    endpoint = f"{MLFLOW_TRACKING_URI.rstrip('/')}/v1/traces"

    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(
        SimpleSpanProcessor(
            OTLPSpanExporter(
                endpoint=endpoint,
                headers={"x-mlflow-experiment-id": "0"},
            )
        )
    )
    # Start instrumenting agno
    AgnoInstrumentor().instrument(tracer_provider=tracer_provider)

    agent = Agent(
        name="Stock Price Agent",
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="You are a stock price agent. Answer questions in the style of a stock analyst.",
    )

    await agent.aprint_response(
        "What is the current price of Tesla? Then find the current price of NVIDIA",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
