"""Save a runtime measurement to SQLite and inspect the stored evaluation."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.performance import PerformanceEval


def main():
    db = SqliteDb(db_file="tmp/evals/performance_db_logging.db")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Answer in one sentence.",
    )

    def answer():
        response = agent.run("What is the capital of France?")
        response.raise_for_status()
        print(response.content)

    evaluation = PerformanceEval(
        telemetry=False,
        name="Db logging",
        db=db,
        func=answer,
        num_iterations=1,
        warmup_runs=0,
        # Memory profiling would call the function a second time.
        measure_memory=False,
    )

    evaluation.run(print_summary=True)

    for record in db.get_eval_runs(limit=1):
        print("Saved evaluation", record.run_id, record.name)


if __name__ == "__main__":
    main()
