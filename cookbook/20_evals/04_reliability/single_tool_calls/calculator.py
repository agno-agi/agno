"""Check the tool name and argument on a single factorial calculation."""

from agno.agent import Agent
from agno.eval.reliability import ReliabilityEval
from agno.tools.calculator import CalculatorTools

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
    instructions="Use the factorial tool for this calculation.",
)

if __name__ == "__main__":
    response = agent.run("Calculate 10 factorial.")
    response.raise_for_status()
    print("Answer:", response.content)

    evaluation = ReliabilityEval(
        telemetry=False,
        name="Check the factorial tool",
        agent_response=response,
        expected_tool_calls=["factorial"],
        expected_tool_call_arguments={"factorial": {"n": 10}},
    )
    evaluation.run(print_results=True)
