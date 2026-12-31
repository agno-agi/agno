"""Time a single awaited model response without extra warm-up calls."""

import asyncio

from agno.agent import Agent
from agno.eval.performance import PerformanceEval

agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions="Answer in one sentence.",
)


async def answer():
    response = await agent.arun("What is the capital of France?")
    response.raise_for_status()
    print(response.content)


evaluation = PerformanceEval(
    telemetry=False,
    name="Async function",
    func=answer,
    num_iterations=1,
    warmup_runs=0,
    # Memory profiling would call the function a second time.
    measure_memory=False,
)

if __name__ == "__main__":
    asyncio.run(evaluation.arun(print_summary=True))
