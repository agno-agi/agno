"""Measure the time it takes an agent to answer a short question."""

from agno.agent import Agent
from agno.eval.performance import PerformanceEval

agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="Answer in one sentence.",
)


def answer():
    response = agent.run("What is the capital of France?")
    response.raise_for_status()
    print(response.content)


evaluation = PerformanceEval(
    telemetry=False,
    name="Simple response",
    func=answer,
    num_iterations=1,
    warmup_runs=0,
    # Memory profiling would call the function a second time.
    measure_memory=False,
)

if __name__ == "__main__":
    evaluation.run(print_summary=True)
