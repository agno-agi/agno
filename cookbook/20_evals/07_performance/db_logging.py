"""Save an agent construction benchmark to SQLite and read back its median time."""

from agno.agent import Agent
from agno.db.schemas.evals import EvalRunRecord
from agno.db.sqlite import SqliteDb
from agno.eval.performance import PerformanceEval


def instantiate_agent():
    return Agent(model="openai:gpt-6.1-terra", instructions="Answer in one sentence.")


if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/performance_db_logging.db")
    evaluation = PerformanceEval(
        name="Agent construction",
        func=instantiate_agent,
        num_iterations=10,
        warmup_runs=1,
        db=db,
        telemetry=False,
    )
    result = evaluation.run(print_summary=True)

    # Other runs may write to this database while the benchmark is running.
    record = db.get_eval_run(result.run_id)
    if not isinstance(record, EvalRunRecord):
        raise RuntimeError(f"Could not load evaluation {result.run_id}.")
    median = record.eval_data["result"]["median_run_time"]
    print("Saved evaluation:", record.run_id)
    print(f"Median construction time: {median * 1_000_000:.1f} microseconds")
