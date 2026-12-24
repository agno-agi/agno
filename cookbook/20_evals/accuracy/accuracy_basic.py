"""Compare one synchronous grade with the average from three asynchronous trials."""

import asyncio

from agno.agent import Agent
from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses
from agno.tools.calculator import CalculatorTools

evaluation = AccuracyEval(
    telemetry=False,
    name="Calculator Evaluation",
    model=OpenAIResponses(id="gpt-6.1-terra"),
    agent=Agent(
        model="openai:gpt-6.1-terra",
        tools=[CalculatorTools()],
    ),
    input="Multiply 10 by 5, then square the result. Show each step.",
    expected_output="2500",
    additional_guidelines="Agent output should include the steps and the final answer.",
    num_iterations=1,
)

if __name__ == "__main__":
    print("One synchronous trial")
    first = evaluation.run(print_results=False, print_summary=False)
    if not first or not first.results:
        raise RuntimeError("The synchronous trial did not return a grade.")
    print("Answer:", first.results[0].output)
    print("Score:", first.results[0].score, "out of 10")
    print("Reason:", first.results[0].reason)

    print("Three asynchronous trials")
    evaluation.num_iterations = 3
    trials = asyncio.run(evaluation.arun(print_results=False, print_summary=False))
    # A missing grade is excluded from the average.
    completed = len(trials.results) if trials else 0
    print(f"Grades returned: {completed}/{evaluation.num_iterations}")
    if (
        trials
        and completed == evaluation.num_iterations
        and trials.avg_score is not None
    ):
        print(f"Average score: {trials.avg_score:.1f}/10")
    else:
        raise RuntimeError("The trial set is incomplete. Check the missing grades.")
