"""
Langfuse Workflows Via OpenInference
====================================

Demonstrates tracing a multi-step Agno workflow in Langfuse.
"""

if __name__ == "__main__":
    import base64
    import os

    from agno.agent import Agent
    from agno.tools.websearch import WebSearchTools
    from agno.workflow.condition import Condition
    from agno.workflow.step import Step
    from agno.workflow.types import StepInput
    from agno.workflow.workflow import Workflow
    from openinference.instrumentation.agno import AgnoInstrumentor
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    LANGFUSE_AUTH = base64.b64encode(
        f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()
    ).decode()
    # os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = (
    #     "https://us.cloud.langfuse.com/api/public/otel"  # US data region
    # )
    os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = (
        "https://cloud.langfuse.com/api/public/otel"  # EU data region
    )
    # os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = "http://localhost:3000/api/public/otel"  # Local deployment (>= v3.22.0)

    os.environ["OTEL_EXPORTER_OTLP_HEADERS"] = (
        f"Authorization=Basic {LANGFUSE_AUTH},x-langfuse-ingestion-version=4"
    )

    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter()))

    # Start instrumenting agno
    AgnoInstrumentor().instrument(tracer_provider=tracer_provider)

    # Basic agents
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        name="Researcher",
        instructions="Research the given topic and provide detailed findings.",
        tools=[WebSearchTools()],
    )

    summarizer = Agent(
        model="openai:gpt-6.1-terra",
        name="Summarizer",
        instructions="Create a clear summary of the research findings.",
    )

    fact_checker = Agent(
        model="openai:gpt-6.1-terra",
        name="Fact Checker",
        instructions="Verify facts and check for accuracy in the research.",
        tools=[WebSearchTools()],
    )

    writer = Agent(
        model="openai:gpt-6.1-terra",
        name="Writer",
        instructions="Write a comprehensive article based on all available research and verification.",
    )

    # Condition evaluator
    def needs_fact_checking(step_input: StepInput) -> bool:
        """Determine if the research contains claims that need fact-checking."""
        return True

    # Workflow steps
    research_step = Step(
        name="research",
        description="Research the topic",
        agent=researcher,
    )

    summarize_step = Step(
        name="summarize",
        description="Summarize research findings",
        agent=summarizer,
    )

    fact_check_step = Step(
        name="fact_check",
        description="Verify facts and claims",
        agent=fact_checker,
    )

    write_article = Step(
        name="write_article",
        description="Write final article",
        agent=writer,
    )

    basic_workflow = Workflow(
        name="Basic Linear Workflow",
        description="Research -> Summarize -> Condition(Fact Check) -> Write Article",
        steps=[
            research_step,
            summarize_step,
            Condition(
                name="fact_check_condition",
                description="Check if fact-checking is needed",
                evaluator=needs_fact_checking,
                steps=[fact_check_step],
            ),
            write_article,
        ],
    )

    print("Running Basic Linear Workflow Example")
    print("=" * 50)

    try:
        basic_workflow.print_response(
            input="Recent breakthroughs in quantum computing",
            stream=True,
        )
    except Exception as e:
        print(f"Error: {e}")
        import traceback

        traceback.print_exc()
