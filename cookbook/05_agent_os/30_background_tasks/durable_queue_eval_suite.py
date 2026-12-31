"""Queue a math evaluation and inspect the saved run after a restart."""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.eval import Case, EvalSuite
from agno.os import AgentOS, QueueConfig
from agno.tools.calculator import CalculatorTools
from fastapi import FastAPI


def app() -> FastAPI:
    url = getenv("DATABASE_URL")
    if not url:
        raise SystemExit("Set DATABASE_URL to a dedicated demo PostgreSQL database.")
    if not getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY before starting the queue worker.")
    db = PostgresDb(db_url=url)
    agent = Agent(
        name="Math Tutor",
        id="math-tutor",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[CalculatorTools()],
        instructions="""\
Use the calculator tools for arithmetic.
Explain the result in one short sentence.""",
    )

    suite = EvalSuite(
        id="math-quality",
        name="Math quality",
        judge_model="openai:gpt-6.1-terra",
        cases=(
            Case(
                name="multiplies",
                agent=agent,
                input="What is 12 times 7?",
                expected_tool_calls=("multiply",),
            ),
            Case(
                name="explains",
                agent=agent,
                input="Explain in one sentence why 2 + 2 = 4.",
                criteria="Gives a short, correct explanation.",
            ),
        ),
    )

    agent_os = AgentOS(
        telemetry=False,
        description="AgentOS with a durable job queue for eval suite runs",
        agents=[agent],
        evals=[suite],
        db=db,
        queue=QueueConfig(
            durable=True,  # queue table lives in the Postgres above
            max_attempts=1,  # After a crash, report failure instead of repeating the suite.
        ),
    )

    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app(), host="127.0.0.1", port=7777)
