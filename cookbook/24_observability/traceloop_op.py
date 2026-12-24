"""
Traceloop Integration
=====================

Demonstrates wrapping Agno calls in Traceloop workflow spans.
"""

if __name__ == "__main__":
    from agno.agent import Agent
    from traceloop.sdk import Traceloop
    from traceloop.sdk.decorators import workflow

    Traceloop.init(app_name="agno_workflows")

    agent = Agent(
        name="AnalysisAgent",
        model="openai:gpt-6.1-terra",
    )

    @workflow(name="data_analysis_pipeline")
    def analyze_data(query: str) -> str:
        """Custom workflow that wraps agent execution."""
        response = agent.run(query)
        response.raise_for_status()
        return response.content

    # The workflow decorator creates a parent span
    result = analyze_data("Analyze the benefits of observability in AI systems")
    print(result)
