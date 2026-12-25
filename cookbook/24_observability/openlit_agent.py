"""Trace an Agno agent or team with OpenLIT and a local collector."""

import argparse
import os


def order_status(order_id: str) -> str:
    """Look up the shipping status of a sample order."""
    return {"A42": "Shipped on Tuesday"}.get(order_id, "Unknown order")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--team", action="store_true", help="Trace delegation to a member."
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--console", action="store_true", help="Print spans to the terminal."
    )
    output.add_argument(
        "--custom", action="store_true", help="Supply a custom tracer provider."
    )
    args = parser.parse_args()

    if args.console:
        os.environ["OTEL_TRACES_EXPORTER"] = "console"

    import openlit
    from agno.agent import Agent

    collector = "http://127.0.0.1:4318"
    if args.console:
        openlit.init(disable_batch=True, disable_metrics=True, disable_events=True)
    elif args.custom:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor

        provider = TracerProvider()
        exporter = OTLPSpanExporter(endpoint=f"{collector}/v1/traces")
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        openlit.init(disable_batch=True, disable_metrics=True, disable_events=True)
    else:
        openlit.init(otlp_endpoint=collector)

    support = Agent(
        id="support",
        name="Order support",
        model="openai:gpt-6.1-terra",
        tools=[order_status],
    )
    prompt = "When did order A42 ship?"
    if args.team:
        from agno.team import Team

        team = Team(
            name="Help desk",
            members=[support],
            model="openai:gpt-6.1-terra",
            instructions="""Delegate shipping questions to Order support.
Use the shipping date in a short reply to the customer.""",
        )

    response = team.run(prompt) if args.team else support.run(prompt)
    response.raise_for_status()
    print(response.content)
