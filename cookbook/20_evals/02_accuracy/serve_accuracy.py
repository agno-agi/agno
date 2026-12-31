"""Grade one calculator answer, then use --serve to inspect saved runs in AgentOS."""

import argparse
import os

from agno.agent import Agent
from agno.db.base import BaseDb
from agno.db.sqlite import SqliteDb
from agno.eval.accuracy import AccuracyEval
from agno.models.openai import OpenAIResponses
from agno.tools.calculator import CalculatorTools

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Start the local API without grading another answer.",
    )
    args = parser.parse_args()
    if args.serve and not os.getenv("OS_SECURITY_KEY", "").strip():
        raise SystemExit("Set OS_SECURITY_KEY before starting the service.")

    db: BaseDb
    if url := os.getenv("EVALS_POSTGRES_URL"):
        from agno.db.postgres import PostgresDb

        db = PostgresDb(db_url=url)
    else:
        db = SqliteDb(db_file="tmp/evals/calculator.db")

    calculator = Agent(
        id="calculator",
        name="Calculator",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[CalculatorTools()],
        instructions="""\
Use the calculator for arithmetic.
Show the calculation and the final answer.""",
    )

    if args.serve:
        import uvicorn
        from agno.os import AgentOS

        app = AgentOS(agents=[calculator], db=db, telemetry=False).get_app()
        uvicorn.run(app, host="127.0.0.1", port=7777)
    else:
        question = "What is 10 factorial?"
        answer = calculator.run(question)
        answer.raise_for_status()
        if not isinstance(answer.content, str) or not answer.content.strip():
            raise RuntimeError("The calculator returned no answer to grade.")

        evaluation = AccuracyEval(
            name="Calculator accuracy",
            model=OpenAIResponses(id="gpt-6.1-terra"),
            agent=calculator,
            db=db,
            input=question,
            expected_output="3628800",
            telemetry=False,
        )
        result = evaluation.run_with_output(output=answer.content)
        if not result or not result.results:
            raise RuntimeError("No grade returned for the answer.")
        if not db.get_eval_run(result.run_id):
            raise RuntimeError("Could not read back the saved evaluation.")
        print(f"Saved evaluation: /eval-runs/{result.run_id}")
