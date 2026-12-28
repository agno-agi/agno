"""Compare calculator filters by solving the same two-step problem."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.tools.calculator import CalculatorTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["basic", "exclude", "full"], default="basic")
    args = parser.parse_args()

    if args.mode == "basic":
        calculator = CalculatorTools(
            include_tools=["add", "subtract", "multiply", "divide"]
        )
    elif args.mode == "exclude":
        calculator = CalculatorTools(
            exclude_tools=["factorial", "is_prime", "exponentiate"]
        )
    else:
        calculator = CalculatorTools()

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[calculator],
        instructions="""\
Use the calculator for each step. Use exponentiation if available.
Otherwise square the intermediate result by multiplying it by itself.
""",
    )
    result = agent.run("Multiply 10 by 5, then square the result.")
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the calculation.")
    for call in result.tools:
        print(call.tool_name, call.tool_args, call.result)
    print(result.content)
