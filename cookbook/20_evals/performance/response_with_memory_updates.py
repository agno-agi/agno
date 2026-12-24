"""Time an answer with automatic memory updates enabled."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.performance import PerformanceEval


def main():
    db = SqliteDb(db_file="tmp/evals/performance_response_with_memory_updates.db")

    user_id = str(uuid4())
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Answer in one sentence.",
        db=db,
        update_memory_on_run=True,
    )

    def answer():
        response = agent.run(
            "My name is Tom and I live in New York. Please remember that.",
            user_id=user_id,
        )
        response.raise_for_status()
        print(response.content)

    evaluation = PerformanceEval(
        telemetry=False,
        name="Response with memory updates",
        func=answer,
        num_iterations=1,
        warmup_runs=0,
        # Memory profiling would call the function a second time.
        measure_memory=False,
    )

    evaluation.run(print_summary=True)
    memories = db.get_user_memories(user_id=user_id)
    print("Memories saved for this user:", len(memories))


if __name__ == "__main__":
    main()
