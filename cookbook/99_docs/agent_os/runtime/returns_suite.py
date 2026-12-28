"""Compare the return policy and link in two saved evaluation runs."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.eval import Case, EvalSuite
from agno.eval.metrics import Cost, FirstText
from agno.os import AgentOS
from agno.scorer import OutputScorer
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(db_file="support.db")
    agent = Agent(
        id="returns",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
        Returns are accepted within 30 days.
        Link to /returns for instructions.
        """,
    )
    suite = EvalSuite(
        id="returns",
        agent=agent,
        cases=[
            Case(
                "deadline",
                "How long can I keep a lamp before returning it?",
                tags=("smoke",),
            ),
            Case("shipping", "Where can I find return instructions?"),
        ],
        scorers=[
            OutputScorer(name="window", required=["30 days"]),
            OutputScorer(name="link", required=["/returns"]),
        ],
        metrics=[FirstText(percentile=50), Cost()],
    )
    return AgentOS(agents=[agent], db=db, evals=[suite], telemetry=False).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
