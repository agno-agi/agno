"""Save the outcome of a factorial tool check and read it from SQLite."""

from agno.agent import Agent
from agno.db.schemas.evals import EvalRunRecord
from agno.db.sqlite import SqliteDb
from agno.eval.reliability import ReliabilityEval
from agno.tools.calculator import CalculatorTools

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/reliability.db")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[CalculatorTools()],
        instructions="Use the factorial tool for this calculation.",
    )

    response = agent.run("Calculate 10 factorial.")
    response.raise_for_status()
    evaluation = ReliabilityEval(
        telemetry=False,
        name="Check the factorial tool",
        agent_response=response,
        expected_tool_calls=["factorial"],
        db=db,
    )
    result = evaluation.run(print_results=True)
    if result is None:
        raise RuntimeError("No tool evaluation returned.")

    record = db.get_eval_run(result.run_id)
    if not isinstance(record, EvalRunRecord):
        raise RuntimeError(f"Could not load evaluation {result.run_id}.")
    print("Saved evaluation:", record.run_id)
    print("Stored verdict:", record.eval_data["eval_status"])
