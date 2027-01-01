"""
ViewChat Via OpenInference
==========================

Demonstrates instrumenting an Agno agent with OpenInference and sending traces to ViewChat.

Setup:
    pip install agno openai yfinance openinference-instrumentation-agno opentelemetry-sdk opentelemetry-exporter-otlp-proto-http

Set VIEW_CHAT_TOKEN and OPENAI_API_KEY before running this example:
    export VIEW_CHAT_TOKEN="<your-viewchat-api-token>"
    export OPENAI_API_KEY="<your-openai-api-key>"

See https://view-chat.com/docs/#opentelemetry for details.
"""

import asyncio
import os

from agno.agent import Agent
from agno.models.openai import OpenAIChat
from agno.tools.yfinance import YFinanceTools
from openinference.instrumentation.agno import AgnoInstrumentor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
VIEW_CHAT_TOKEN = os.getenv("VIEW_CHAT_TOKEN")
if not VIEW_CHAT_TOKEN:
    raise SystemExit("Set VIEW_CHAT_TOKEN before running this example.")

# ViewChat's ingestion endpoint speaks standard OTLP over HTTP. The exporter
# appends "/v1/traces" to the base OTEL_EXPORTER_OTLP_ENDPOINT.
os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = "https://api.view-chat.com"
os.environ["OTEL_EXPORTER_OTLP_HEADERS"] = f"Authorization=Bearer {VIEW_CHAT_TOKEN}"

tracer_provider = TracerProvider()
tracer_provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter()))

# Start instrumenting agno
AgnoInstrumentor().instrument(tracer_provider=tracer_provider)


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
agent = Agent(
    name="Stock Price Agent",
    model=OpenAIChat(id="gpt-5.2"),
    tools=[YFinanceTools()],
    instructions="You are a stock price agent. Answer questions in the style of a stock analyst.",
)


# ---------------------------------------------------------------------------
# Run Example
# ---------------------------------------------------------------------------
async def main() -> None:
    await agent.aprint_response(
        "What is the current price of Tesla? Then find the current price of NVIDIA",
        stream=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
