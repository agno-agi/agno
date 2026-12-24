"""Save an accuracy score to SQLite and look up the saved evaluation."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses
from agno.tools.calculator import CalculatorTools

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/accuracy.db")

    evaluation = AccuracyEval(
        telemetry=False,
        db=db,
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

    result = evaluation.run(print_results=True)
    if result and result.results:
        print("Meets the 8/10 target", result.avg_score >= 8)
    else:
        print("No grade returned.")

    for record in db.get_eval_runs(limit=1):
        print("Saved evaluation", record.run_id, record.name)
