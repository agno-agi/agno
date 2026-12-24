"""
LangSmith Via OpenInference
===========================

Demonstrates instrumenting an Agno agent with OpenInference and sending traces to LangSmith.
"""

if __name__ == "__main__":
    import os

    from agno.agent import Agent
    from agno.tools.websearch import WebSearchTools
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    endpoint = "https://eu.api.smith.langchain.com/otel/v1/traces"
    headers = {
        "x-api-key": os.environ["LANGSMITH_API_KEY"],
        "Langsmith-Project": os.environ["LANGSMITH_PROJECT"],
    }

    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(
        SimpleSpanProcessor(OTLPSpanExporter(endpoint=endpoint, headers=headers))
    )

    # Start instrumenting agno
    AgnoInstrumentor().instrument(tracer_provider=tracer_provider)

    agent = Agent(
        name="Stock Market Agent",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
    )

    agent.print_response("What is news on the stock market?")
