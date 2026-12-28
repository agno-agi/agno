"""Compare the Langfuse traces of a workflow with and without fact-checking."""

if __name__ == "__main__":
    import base64
    import os
    from argparse import ArgumentParser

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

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-fact-check",
        action="store_true",
        help="Omit verification to compare the step traces.",
    )
    args = parser.parse_args()

    credentials = (
        f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}"
    )
    token = base64.b64encode(credentials.encode()).decode()
    exporter = OTLPSpanExporter(
        endpoint="https://cloud.langfuse.com/api/public/otel/v1/traces",
        headers={
            "Authorization": f"Basic {token}",
            "x-langfuse-ingestion-version": "4",
        },
    )
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))

    AgnoInstrumentor().instrument(tracer_provider=tracer_provider)

    # Basic agents
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        name="Researcher",
        instructions="""\
Research the given topic using web search.
Give specific findings and cite the source for each one.
""",
        tools=[WebSearchTools()],
    )

    summarizer = Agent(
        model="openai:gpt-6.1-terra",
        name="Summarizer",
        instructions="""\
Summarize the research findings.
Keep the source links next to the claims they support.
""",
    )

    fact_checker = Agent(
        model="openai:gpt-6.1-terra",
        name="Fact Checker",
        instructions="""\
Verify facts against the sources using web search.
Flag claims you could not confirm and keep the citations.
""",
        tools=[WebSearchTools()],
    )

    writer = Agent(
        model="openai:gpt-6.1-terra",
        name="Writer",
        instructions="""\
Write a comprehensive article from the research and any verification notes.
Cite the sources and qualify uncertain claims.
""",
    )

    def needs_fact_checking(step_input: StepInput) -> bool:
        return not args.skip_fact_check

    workflow = Workflow(
        name="Basic Linear Workflow",
        steps=[
            Step(name="research", agent=researcher),
            Step(name="summarize", agent=summarizer),
            Condition(
                name="fact_check_condition",
                evaluator=needs_fact_checking,
                steps=[Step(name="fact_check", agent=fact_checker)],
            ),
            Step(name="write_article", agent=writer),
        ],
    )
    workflow.print_response("Recent breakthroughs in quantum computing", stream=True)
