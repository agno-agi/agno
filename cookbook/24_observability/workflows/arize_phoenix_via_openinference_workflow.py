"""
Arize Phoenix Workflow Via OpenInference
========================================

Demonstrates tracing a multi-step Agno workflow in Arize Phoenix.
"""

if __name__ == "__main__":
    import os

    from agno.agent import Agent
    from agno.tools.websearch import WebSearchTools
    from agno.workflow.condition import Condition
    from agno.workflow.step import Step
    from agno.workflow.types import StepInput
    from agno.workflow.workflow import Workflow
    from phoenix.otel import register

    if not os.getenv("ARIZE_PHOENIX_API_KEY"):
        raise ValueError(
            "Set ARIZE_PHOENIX_API_KEY before starting the Phoenix exporter."
        )
    if not os.getenv("PHOENIX_COLLECTOR_ENDPOINT"):
        raise ValueError(
            "Set PHOENIX_COLLECTOR_ENDPOINT to your Phoenix organization URL."
        )

    # Phoenix reads its bearer token from PHOENIX_API_KEY.
    os.environ["PHOENIX_API_KEY"] = os.environ["ARIZE_PHOENIX_API_KEY"]

    tracer_provider = register(
        project_name="default",  # Default is 'default'
        auto_instrument=True,  # Automatically use the installed OpenInference instrumentation
    )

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
