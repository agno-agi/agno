"""Check required and additional tool names on one calculation."""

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
    print("Answer:", response.content)

    strict = ReliabilityEval(
        telemetry=False,
        name="Require both operations and reject other tools",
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
    print(strict.name)
    strict.run(print_results=True)
    print(subset.name)
    subset.run(print_results=True)
