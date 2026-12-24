"""Compare exact and subset matching on the same pair of calculator calls."""

from agno.agent import Agent
from agno.eval.reliability import ReliabilityEval
from agno.tools.calculator import CalculatorTools

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
    instructions="Use the calculator tools for each operation in the order requested.",
)

if __name__ == "__main__":
    response = agent.run("Multiply 10 by 5, then raise the result to the power of 2.")
    response.raise_for_status()
    exact = ReliabilityEval(
        telemetry=False,
        name="Require both operations",
        agent_response=response,
        expected_tool_calls=["multiply", "exponentiate"],
    )
    subset = ReliabilityEval(
        telemetry=False,
        name="Require multiplication and allow other calls",
        agent_response=response,
        expected_tool_calls=["multiply"],
        allow_additional_tool_calls=True,
    )
    print(exact.name)
    exact.run(print_results=True)
    print(subset.name)
    subset.run(print_results=True)
