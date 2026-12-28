"""Measure the time and memory required to construct an agent."""

from agno.agent import Agent
from agno.eval.performance import PerformanceEval


def instantiate_agent():
    return Agent(model="openai:gpt-6.1-terra", instructions="Answer in one sentence.")


instantiation_perf = PerformanceEval(
    name="Instantiation Performance",
    func=instantiate_agent,
    num_iterations=10,
    warmup_runs=1,
    telemetry=False,
)

if __name__ == "__main__":
    instantiation_perf.run(print_summary=True)
