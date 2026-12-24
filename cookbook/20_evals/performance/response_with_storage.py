"""Time two turns in a shared SQLite session, including loading the first answer."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.performance import PerformanceEval
from agno.models.openai import OpenAIResponses


def main():
    db = SqliteDb(db_file="tmp/evals/performance_response_with_storage.db")

    session_id = str(uuid4())
    agent = Agent(
        # Replay the saved history instead of continuing a provider-side response.
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        instructions="Answer in one sentence.",
        db=db,
        add_history_to_context=True,
    )

    def answer():
        introduction = agent.run(
            "What is the capital of France?", session_id=session_id
        )
        introduction.raise_for_status()
        response = agent.run(
            "Which river flows through that city?", session_id=session_id
        )
        response.raise_for_status()
        print(response.content)

    evaluation = PerformanceEval(
        telemetry=False,
        name="Response with storage",
        func=answer,
        num_iterations=1,
        warmup_runs=0,
        # Memory profiling would call the function a second time.
        measure_memory=False,
    )

    evaluation.run(print_summary=True)

    session = agent.get_session(session_id=session_id)
    if session is None:
        raise RuntimeError("Could not load the saved conversation.")
    print("Saved turns:", len(session.runs or []))


if __name__ == "__main__":
    main()
