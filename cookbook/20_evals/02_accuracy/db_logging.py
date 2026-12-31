"""Save an accuracy score to SQLite and look up the saved evaluation."""

from agno.agent import Agent
from agno.db.schemas.evals import EvalRunRecord
from agno.db.sqlite import SqliteDb
from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses
from agno.tools.calculator import CalculatorTools

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/accuracy.db")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[CalculatorTools()],
    )

    evaluation = AccuracyEval(
        telemetry=False,
        db=db,
        name="Calculator Evaluation",
        model=OpenAIResponses(id="gpt-6.1-terra"),
        agent=agent,
        input="Multiply 10 by 5, then square the result. Show each step.",
        expected_output="2500",
        additional_guidelines="Agent output should include the steps and the final answer.",
        num_iterations=1,
    )

    answer = agent.run(evaluation.input)
    answer.raise_for_status()
    if not isinstance(answer.content, str) or not answer.content.strip():
        raise RuntimeError("The answer is empty. Skipping the judge.")
    result = evaluation.run_with_output(
        output=answer.content, print_results=False, print_summary=False
    )
    if not result or not result.results:
        raise RuntimeError("No grade returned for this answer.")

    # Use this evaluation's ID even when earlier attempts share the same database.
    record = db.get_eval_run(result.run_id)
    if not isinstance(record, EvalRunRecord):
        raise RuntimeError(f"Could not load evaluation {result.run_id}.")
    grade = record.eval_data["results"][0]
    print("Saved evaluation:", record.run_id)
    print("Answer:", grade["output"])
    print("Accuracy:", grade["score"], "out of 10")
    print("Reason:", grade["reason"])
