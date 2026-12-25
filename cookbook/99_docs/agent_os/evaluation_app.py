"""Measure agent construction and view saved performance results in AgentOS."""

from argparse import ArgumentParser

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval.performance import PerformanceEval
from agno.os import AgentOS


def build_agent() -> Agent:
    return Agent(
        id="editor",
        model="openai:gpt-6.1-terra",
        instructions="Edit release notes.",
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help="Serve the saved results.")
    args = parser.parse_args()
    db = SqliteDb(db_file="tmp/evaluation.db")

    if args.serve:
        app = AgentOS(id="editor-timings", db=db).get_app()
        uvicorn.run(app, host="127.0.0.1", port=7777)
    else:
        result = PerformanceEval(
            name="Build editor",
            func=build_agent,
            num_iterations=20,
            warmup_runs=2,
            measure_memory=False,
            show_spinner=False,
            db=db,
        ).run()
        print("Evaluation", result.run_id)
        print(f"Average construction time: {result.avg_run_time:.6f} seconds")
