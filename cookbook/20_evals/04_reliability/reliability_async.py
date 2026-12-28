"""Await both the agent response and the tool call evaluation."""

import asyncio

from agno.agent import Agent
from agno.eval.reliability import ReliabilityEval
from agno.tools.calculator import CalculatorTools

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
    instructions="Use the factorial tool for this calculation.",
)


async def main():
    response = await agent.arun("Calculate 10 factorial.")
    response.raise_for_status()
    print("Answer:", response.content)

    evaluation = ReliabilityEval(
        telemetry=False, agent_response=response, expected_tool_calls=["factorial"]
    )
    await evaluation.arun(print_results=True)


if __name__ == "__main__":
    asyncio.run(main())
