"""Compare a calculator-assisted answer with the expected factorial."""

from agno.agent import Agent
from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses
from agno.tools.calculator import CalculatorTools

evaluation = AccuracyEval(
    telemetry=False,
    name="Tools Evaluation",
    model=OpenAIResponses(id="gpt-6.1-terra"),
    agent=Agent(
        model="openai:gpt-6.1-terra",
        tools=[CalculatorTools()],
    ),
    input="What is 10 factorial? Use the calculator.",
    expected_output="3628800",
)

if __name__ == "__main__":
    result = evaluation.run(print_results=True)
    if result and result.results:
        print("Meets the 8/10 target", result.avg_score >= 8)
    else:
        print("No grade returned.")
