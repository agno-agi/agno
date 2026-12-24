"""Check a factorial call, then verify the arguments to a multiplication."""

from agno.agent import Agent
from agno.eval.reliability import ReliabilityEval
from agno.tools.calculator import CalculatorTools

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
    instructions="Use the calculator tools for each operation in the order requested.",
)

if __name__ == "__main__":
    response = agent.run("Calculate 10 factorial.")
    response.raise_for_status()
    evaluation = ReliabilityEval(
        telemetry=False,
        name="Check the factorial tool",
        agent_response=response,
        expected_tool_calls=["factorial"],
    )
    evaluation.run(print_results=True)

    product = agent.run("Multiply 10 by 5.")
    product.raise_for_status()
    arguments = ReliabilityEval(
        telemetry=False,
        name="Check multiplication inputs",
        agent_response=product,
        expected_tool_calls=["multiply"],
        expected_tool_call_arguments={"multiply": {"a": 10, "b": 5}},
    )
    arguments.run(print_results=True)
