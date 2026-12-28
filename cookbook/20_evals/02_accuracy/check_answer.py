"""Compare one synchronous grade with the average from three asynchronous trials."""

import asyncio
from statistics import mean
from uuid import uuid4

from agno.agent import Agent
from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses
from agno.tools.calculator import CalculatorTools

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[CalculatorTools()],
)

evaluation = AccuracyEval(
    telemetry=False,
    name="Calculator Evaluation",
    model=OpenAIResponses(id="gpt-6.1-terra"),
    agent=agent,
    input="Multiply 10 by 5, then square the result. Show each step.",
    expected_output="2500",
    additional_guidelines="Agent output should include the steps and the final answer.",
)


async def run_trials(count: int) -> None:
    scores = []
    for _ in range(count):
        answer = await agent.arun(evaluation.input, session_id=str(uuid4()))
        answer.raise_for_status()
        if not isinstance(answer.content, str) or not answer.content.strip():
            raise RuntimeError("The answer is empty. Skipping the judge.")
        trial = await evaluation.arun_with_output(
            output=answer.content, print_results=False, print_summary=False
        )
        if trial and trial.results:
            scores.append(trial.results[0].score)

    print(f"Grades returned: {len(scores)}/{count}")
    if len(scores) != count:
        raise RuntimeError("The trial set is incomplete. Check the missing grades.")
    print(f"Average score: {mean(scores):.1f}/10")


if __name__ == "__main__":
    print("One synchronous trial")
    answer = agent.run(evaluation.input)
    answer.raise_for_status()
    if not isinstance(answer.content, str) or not answer.content.strip():
        raise RuntimeError("The answer is empty. Skipping the judge.")
    first = evaluation.run_with_output(
        output=answer.content, print_results=False, print_summary=False
    )
    if not first or not first.results:
        raise RuntimeError("The synchronous trial did not return a grade.")
    print("Answer:", first.results[0].output)
    print("Score:", first.results[0].score, "out of 10")
    print("Reason:", first.results[0].reason)

    print("Three asynchronous trials")
    asyncio.run(run_trials(3))
