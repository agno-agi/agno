"""Grade a supplied answer without asking a second agent to generate one."""

from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses

evaluation = AccuracyEval(
    telemetry=False,
    name="Given Answer Evaluation",
    model=OpenAIResponses(id="gpt-6.1-terra"),
    input="Multiply 10 by 5, then square the result. Show each step.",
    expected_output="2500",
)

if __name__ == "__main__":
    evaluation.run_with_output(
        output="10 × 5 = 50, then 50² = 2500.", print_results=True
    )
