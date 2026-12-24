"""Score a decimal comparison and allow the answer to include an explanation."""

from agno.agent import Agent
from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses
from agno.tools.calculator import CalculatorTools

evaluation = AccuracyEval(
    telemetry=False,
    name="Comparison Evaluation",
    model=OpenAIResponses(id="gpt-6.1-terra"),
    agent=Agent(
        model="openai:gpt-6.1-terra",
        tools=[CalculatorTools()],
        instructions="Use subtraction to compare the two numbers.",
    ),
    input="Which is larger, 9.11 or 9.99?",
    expected_output="9.99",
    additional_guidelines="Allow extra explanation if the comparison is correct.",
)

if __name__ == "__main__":
    result = evaluation.run(print_results=True)
    if result and result.results:
        print("Meets the 8/10 target", result.avg_score >= 8)
    else:
        print("No grade returned.")
